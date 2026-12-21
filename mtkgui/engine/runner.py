# -*- coding: utf-8 -*-
"""Test flow runner - the run state machine (mtkgui.engine.TestRunner).

Extracted verbatim from mtkgui.test_workflow_page.py (task T2, pure
extraction + API, no behavior change): ICT/FCT/op step execution, the
100 ms run timer with per-step Wait/Timeout handling, the pre-FCT
console connect step, Virtual-mode console/RF steps, the power-rails
capture row, stop strategies ("Stop if failure" / "Stop if any
short"), Long Run cycles, result rollup and the abort paths.

Contract (docs/interface_spec.md §3):
  * signals: step_started(int), step_finished(int, StepResult),
    run_finished(dict summary), plus the page bridge signals
    cycle_reset() / stage_skipped(int, str).
  * control: start(lr_total), abort(), run_demo(), reset_results().

The runner is UI-free. It reaches the live run-control data through
the "RunnerEnv" bridge implemented by the workflow page (and by the
headless demo environment): steps / enables / waits / rails / rack /
multi_console plus the rendering hooks _render_step, _store_rail_capture,
_log, _set_phase, ...  Real-mode instrument access goes through the
optional env.gateway (mtkgui.engine.instruments.RealGateway); Virtual
mode keeps the VirtualRack; without both the legacy placeholder
verdicts are kept (no behavior change).
"""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QObject, QTimer, Signal

from ..qt_guard import qt_safe
from ..report_paths import dut_folder
from .failures import FailureKind, classify_exception, failure_log_line
from .fct_vars import build_static_variables
from .policies import normalize_retry_count, policy_abort_reason, rollup
from .rails import ai_wave_review
from .results import StepResult, StepStatus
from .steps import (
    CONSOLE_KINDS,
    MESSAGE_CONSOLE_KINDS,
    console_keyword_fallback,
    display_text,
    is_impedance_short,
    meas_instrument_abbr,
    op_instrument_abbr,
    parse_console_step,
)

def _env_plan_dir(env) -> str:
    path = str(getattr(env, "project_path", "") or "").strip()
    return os.path.dirname(os.path.abspath(path)) if path else ""


# display text -> StepStatus (inverse of steps.display_text)
_STATUS_TO_ENUM = {
    "PASS": StepStatus.PASS, "Done": StepStatus.DONE,
    "FAIL": StepStatus.FAIL, "Error": StepStatus.ERROR,
    "IGNORE": StepStatus.IGNORED, "Ignore": StepStatus.IGNORED,
    "RUNNING": StepStatus.RUNNING, "TBD": StepStatus.TBD,
    "WARN": StepStatus.IGNORED,
}

#: _run_op verdict string -> row status.  Op steps report "Done" /
#: "Error"; "Fail" / "Ignore" remain for operator-judged outcomes.
_OP_VERDICT_STATUS = {"Done": StepStatus.DONE, "Fail": StepStatus.FAIL,
                      "Ignore": StepStatus.IGNORED}


def op_verdict_status(verdict: str) -> StepStatus:
    """Map a :meth:`TestRunner._run_op` verdict to the row status."""
    return _OP_VERDICT_STATUS.get(verdict, StepStatus.ERROR)


def resolve_flash_tool_path(params: dict, equipment_path: str) -> str:
    """Resolve one flash row's executable at RUN time.

    An imported Node 03 GUI item, or a Node 06 row with a blank tool
    path, takes the Equipment "HOST PC ▸ Flash Tool Path".  A
    hand-written non-blank Node 06 path wins.  Blank everywhere means
    an operator-confirmed manual flash.
    """
    params = dict(params or {})
    current = str(params.get("flash_gui_path") or "").strip()
    if params.get("firmware_item_id") or not current:
        return str(equipment_path or "").strip()
    return current


#: v2-9b: the retired single-row DAQ AI capture name.  The builder emits
#: the "DAQ AI Start" / "DAQ AI End" op pair instead; a YAML still
#: carrying this row is refused by yaml_validation.
DAQ_AI_STEP_NAME = "DAQ AI - Power rails"


def stage_verdict(results: dict, kind: str) -> str | None:
    """Roll up one Overall Flow stage from its child rows (M116).

    Returns ``rollup()`` of the ``(kind, row)`` subset only - ignored
    rows are excluded by :func:`rollup` itself, so a stage with nothing
    judged yields ``None``.
    """
    return rollup({key: value for key, value in results.items()
                   if key[0] == kind})


class TestRunner(QObject):
    """Executes one test cycle: the step list produced by the page's
    _steps_template / the headless sequence template."""

    # --- interface_spec.md §3 signals ---
    step_started = Signal(int)                  # step index
    step_finished = Signal(int, object)         # step index + StepResult
    run_finished = Signal(dict)                 # summary report
    # --- page bridge signals (rendering side effects) ---
    cycle_reset = Signal()
    stage_skipped = Signal(int, str)            # stage row + log text
    # M103: every state transition funnels through _transition(), so the
    # GUI's run-state lock hears every change from this one signal.
    state_changed = Signal(str)                 # new state name

    def __init__(self, env):
        super().__init__(env if isinstance(env, QObject) else None)
        self.env = env
        # run-control state machine (P1 standardization):
        #   idle    ready to start
        #   running cycle in progress
        #   paused  operator pause: checkpoint kept, resumable
        #   aborted operator terminate: run ended, IGNORE result
        #   frozen  safety freeze: unexpected error / intervention
        # Terminal states (aborted / frozen) must be reset back to idle
        # (reset_state / start auto-reset) before a new run can start.
        self.state = "idle"
        # v2-9b: DAQ AI Start armed the rails capture for this run
        self._rails_armed = False
        self._pause_requested = False
        self._interrupted = False
        self._timeout_retried = False
        self._wait_done = False
        # R3: whether the current step may ask the operator (Run
        # button) - False in Run Demo / smoke.  Set by
        # _exec_with_retry; the ICT executor reads it.
        self._op_interactive = True
        self._run_steps: list[tuple] = []
        self._run_index = 0
        # M200: the static FCT variable table is frozen for one run.
        self._fct_vars_cache = None
        # pre-FCT console connect step ("fctconn"): open every console
        # channel the project YAML defines. The worker threads run in
        # the background, so the step polls until they are up or the
        # timeout (seconds) elapses.
        self.fct_connect_timeout = 10.0
        self._fctconn_pending: list[str] = []
        self._fctconn_failed: list[str] = []
        self._fctconn_deadline = 0.0
        # pending FCT console step (Virtual mode): the step sent its
        # command / armed its keyword wait on the simulated DUT and the
        # run timer polls the channel read buffer until a keyword shows
        # up or the step timeout elapses
        self._fct_console_wait: dict | None = None
        # M78-3: effective app-level stall watchdog (Tools > FCT
        # Watchdog), re-read at every run start; 0 disables it.
        self._watchdog_s = 8.0
        # M78-4: run-purity offsets - the read position each channel is
        # allowed to judge from (0 right after the Run-press clear).
        self.run_start_offsets: dict = {}
        # M80-F: local paths this run pulled from the DUT (fat.log preference)
        self.run_pulled_files: list = []
        # M238: the parsed fat.py Summary table of THIS run.  The FAT
        # row that runs the suite fills it; the read-out rows (no
        # command of their own) pick their verdicts out of it.  It must
        # live on the runner because every row builds its own
        # FctContext - a per-context cache is always empty for the
        # read-out rows.
        self.fat_cache: dict = {}
        #: firmware flash runs captured in FCT order (DUT report source)
        self.firmware_flash_logs: list = []
        self.run_id = ""
        # FCT message tests open a modal operator dialog during a real
        # run; the run timer keeps ticking (100 ms) and must not
        # re-enter _run_step while the dialog is open
        self._fct_dialog_open = False
        # long run: repeat whole cycles with a pause in between
        self._lr_total = 1
        self._lr_done = 0
        self._run_start = 0.0
        self._stage_start = 0.0
        # per-step verdict tracking for the engine-side result rollup
        # (replaces reading the UI table cells)
        self._results: dict[tuple, str] = {}
        self._measured: dict[tuple, object] = {}
        self._run_timer = QTimer(self)
        self._run_timer.setInterval(100)  # one test step every 100 ms
        self._run_timer.timeout.connect(self._run_step)
        self._lr_wait_timer = QTimer(self)
        self._lr_wait_timer.setSingleShot(True)
        self._lr_wait_timer.timeout.connect(self._start_next_cycle)
        # basic fault-policy retry: 0 = off (legacy behavior).  Set via
        # set_retry(count, source) so the parameter stays normalized and
        # its origin stays traceable (default / yaml / cli)
        self.retry_count = 0
        self.retry_source = "default"

    def set_retry(self, count, source: str = "default") -> None:
        """Configure the basic fault-policy retry (spec §3).

        The count is normalized through the single clamping entry point
        (policies.normalize_retry_count: non-negative integer, invalid
        input -> 0) and the configuration source is recorded so every
        run start can trace where the setting came from."""
        self.retry_count = normalize_retry_count(count)
        self.retry_source = str(source)

    # ------------------------------------------------- state machine (P1)
    # strictly legal transitions; anything else raises RuntimeError so
    # no illegal state flow can leave residual state behind
    _LEGAL_TRANSITIONS = {
        "idle": {"running"},
        "running": {"paused", "aborted", "frozen", "idle"},
        "paused": {"running", "aborted", "frozen", "idle"},
        "aborted": {"idle"},
        "frozen": {"idle"},
    }

    def _transition(self, new_state: str, trigger: str) -> None:
        """Move to new_state via the legal-transition table and leave a
        structured, traceable log line (state change + trigger)."""
        legal = self._LEGAL_TRANSITIONS.get(self.state, set())
        if new_state not in legal:
            raise RuntimeError(
                f"illegal state transition: {self.state} -> {new_state}")
        old = self.state
        self.state = new_state
        self.env._log(f"[STATE] {old} -> {new_state} (trigger={trigger})")
        self.state_changed.emit(new_state)

    @property
    def can_start(self) -> bool:
        """True when start() may begin a run from the current state."""
        return self.state in ("idle", "aborted", "frozen")

    def pause(self) -> None:
        """Operator pause: takes effect at the next step boundary (a
        safe checkpoint).  The checkpoint is the run index itself: no
        completed step is re-executed and no collected result is lost."""
        if self.state != "running":
            raise RuntimeError(
                f"pause requires state 'running' (got '{self.state}')")
        self._pause_requested = True
        self._run_timer.stop()      # stop further scheduling
        self.env._log("Pause requested -> takes effect at the next "
                      "step boundary")

    def resume(self) -> None:
        """Continue a paused run from the stored checkpoint (no cycle
        reset, no re-execution of finished steps)."""
        if self.state != "paused":
            raise RuntimeError(
                f"resume requires state 'paused' (got '{self.state}')")
        self._pause_requested = False
        self._transition("running", "operator")
        self._run_timer.start()

    def freeze(self, reason: str = "unexpected error") -> None:
        """Safety freeze: park the engine in a stable, non-running
        state without losing collected data (no dangling timers or
        pending waits).  Used for unexpected exceptions and manual
        intervention; reset_state() / start() unfreezes."""
        if self.state not in ("running", "paused"):
            return
        self._run_timer.stop()
        self._lr_wait_timer.stop()
        self._fct_console_wait = None
        self._pause_requested = False
        self._transition("frozen", "system")
        self.env._log(f"Engine frozen: {reason}")
        self.run_finished.emit(
            {"reason": "stop", "progress": False, "total": 0,
             "cycle_s": time.monotonic() - self._run_start,
             "reset_phase": True, "remaining": [], "counted": False})

    def reset_state(self) -> str:
        """Roll a terminal / paused engine back to 'idle' (results and
        logs are kept; the next start() opens a fresh cycle)."""
        if self.state == "idle":
            return "idle"
        self._run_timer.stop()
        self._lr_wait_timer.stop()
        self._fct_console_wait = None
        self._pause_requested = False
        self._transition("idle", "reset")
        return self.state

    # ------------------------------------------------------------ result
    def reset_results(self) -> None:
        """Clear the engine-side verdict tracking (clear_results)."""
        self._results.clear()
        self._measured.clear()

    def verdict(self) -> str | None:
        """Overall Result rollup: "FAIL" if any non-ignored step
        FAIL/ERROR, "Pending" if any step is TBD (measured but no
        limit), "PASS" if any step judged good, None when nothing
        judged yet (policies.rollup)."""
        return rollup(self._results)

    def _put(self, kind: str, row: int, status, measured=None,
             duration: float | None = None) -> None:
        """Render one step result through the env and track it."""
        key = (kind, row)
        if isinstance(status, StepStatus):
            hint = self._kind_hint(kind, row)
            self._results[key] = display_text(status, hint)
        else:  # legacy verdict string ("PASS"/"Done"/"FAIL"/"Error")
            self._results[key] = status
        if measured is not None:
            self._measured[key] = measured
        self.env._render_step(kind, row, status, measured, duration)

    def _kind_hint(self, kind: str, row: int) -> str:
        """"op" for operation steps (they display "Done" on success)."""
        env = self.env
        try:
            if kind == "ict":
                return "op" if env.ict_steps[row][0] == "op" else ""
            if kind == "fct":
                k = env.fct_kinds[row] if row < len(env.fct_kinds) else ""
                return "op" if k == "op" else ""
        except (IndexError, KeyError, TypeError):
            return ""
        return ""

    def _step_result(self, kind: str, args: tuple) -> StepResult:
        """Build the StepResult payload for the step_finished signal."""
        if not args:
            return StepResult(status=StepStatus.PASS)
        key = (kind, args[0])
        text = self._results.get(key, "")
        return StepResult(
            status=_STATUS_TO_ENUM.get(text, StepStatus.RUNNING),
            measured=self._measured.get(key),
            duration_s=max(0.0, time.monotonic()
                           - getattr(self, "_step_t0", self._run_start)),
            message=text)

    def _step_label(self, kind: str, row: int) -> str:
        """Human-readable step name for log lines."""
        env = self.env
        try:
            if kind == "ict":
                return env.ict_steps[row][1]
            if kind == "fct":
                return env.fct_rows[row]
        except (IndexError, TypeError):
            pass
        return f"{kind}#{row}"

    def _exec_with_retry(self, kind: str, args: tuple,
                         interactive: bool | None = None) -> None:
        """Execute one step; on FAIL/ERROR re-execute it up to
        ``retry_count`` times (basic fault-policy retry, default 0 =
        off).  Retry happens BEFORE the stop policies are evaluated, so
        a step that recovers never aborts the run; if the operator
        aborted during the step (e.g. Stop pressed while a message
        dialog was open) no retry is made."""
        retries = normalize_retry_count(
            getattr(self, "retry_count", 0) or 0)
        attempt = 0
        while True:
            # R3: interactivity travels on the runner (not the
            # _exec_ict_row signature) - the ICT row executor keeps its
            # 1-arg contract that tests monkeypatch
            self._op_interactive = (True if interactive is None
                                    else interactive)
            if kind == "ict":
                self._exec_ict_row(args[0])
            elif kind == "fct":
                if interactive is None:
                    self._exec_fct_row(args[0])
                else:
                    self._exec_fct_row(args[0], interactive=interactive)
            else:
                self._complete_stage(args[0])
            if (attempt >= retries or self._interrupted
                    or self._step_result(kind, args).status
                    not in (StepStatus.FAIL, StepStatus.ERROR)):
                return
            attempt += 1
            self.env._log(
                f"{self._step_label(kind, args[0])} -> FAIL/ERROR "
                f"(attempt {attempt - 1}) -> Retry {attempt}/{retries}")

    # ------------------------------------------------------- op helpers
    def _run_op(self, tag: str, name: str, params: dict | None,
                interactive: bool = True) -> str:
        """Execute one standard operation step; returns "Done" / "Fail"
        / "Ignore" / "Error".

        Virtual mode drives the simulated rack; Real mode goes through
        the instrument gateway.  REAL MODE NEVER SIMULATES: without a
        gateway an op is an equipment fault -> Error (the stop policies
        then apply).
        """
        env = self.env
        gw = getattr(env, "gateway", None)
        virtual = getattr(env, "virtual_mode", False)
        self._last_op_error = ""     # reason surfaced in the row detail
        if env.rack is not None:
            m = env.rack.execute_op(name, params)
            for line in m.lines:
                env._log(f"{tag} op {name}: {line}")
            if m.verdict == "Error":
                env._instrument_error(op_instrument_abbr(params))
                return "Error"
            env._log(f"{tag} op {name}: Done")
            return "Done"
        if gw is not None:
            # M38: the fixture type (login global) lives on the environment
            # and is pushed into the gateway for every fixture op
            try:
                gw.fixture_type = str(
                    getattr(env, "fixture_type", "ATE") or "ATE")
            except Exception:        # pragma: no cover - defensive
                pass
            out = gw.execute_op(name, params)
        elif virtual:
            out = None
        else:
            abbr = op_instrument_abbr(params)
            env._instrument_error(abbr)
            self._last_op_error = (
                f"instrument not connected (Real mode): {abbr}")
            env._log(f"{tag} op {name}: no instrument gateway "
                     f"connected (Real mode) - {abbr} not connected "
                     f"-> Error")
            return "Error"
        if out is not None:
            for line in out.lines:
                env._log(f"{tag} op {name}: {line}")
            if getattr(out, "verdict", "Done") == "Error":
                env._instrument_error(op_instrument_abbr(params))
                # keep the gateway's reason for the row detail
                self._last_op_error = " | ".join(
                    out.lines) or "instrument error"
                return "Error"
            if getattr(out, "verdict", "Done") == "Fail":
                # M38: a failed fixture expectation (mismatch / unexpected
                # level) -> the row is a FAIL with the expectation text
                self._last_op_error = (getattr(out, "text", "") or
                                       " | ".join(out.lines) or "FAIL")
                env._log(f"{tag} op {name}: Fail")
                return "Fail"
        env._log(f"{tag} op {name}: Done")
        return "Done"

    def _warn_dut_ip_mismatch(self, name: str, dut_ip: str,
                             expected: str = "", label: str = "") -> None:
        """M41: a network setup that emits a DUT IP different from the
        Console SSH DUT IP logs a WARNING (never a hard fail)."""
        if not dut_ip or not label:
            return
        if expected and expected != dut_ip:
            self.env._log(f"[WARN] FCT {name}: {label} {dut_ip} differs "
                          f"from the configured console SSH DUT IP "
                          f"{expected} - SFTP/SSH steps use the console "
                          f"value")

    # ------------------------------------------------------ ICT staging
    def _exec_ict_row(self, r: int) -> None:
        """Execute one ICT test-case row.

        Virtual mode drives the simulated rack: op steps move the
        fixture / PSU state machines, measurement rows receive
        stochastic instrument readings judged against the YAML limits,
        and the DAQ AI row captures the power-rails up sequence.  Rows
        flagged through the context menu (ict_sim_fail) force a FAIL.
        Real mode goes through the instrument gateway; without one the
        row is an honest equipment Error - Real mode never simulates."""
        env = self.env
        env._fill_ict_row(r, placeholder=False)
        env._highlight_step("ict", r)
        step = env.ict_steps[r]
        kind, name = step[0], step[1]
        unit, measured, lo, hi = step[2], step[3], step[4], step[5]
        params = step[6] if len(step) > 6 else None

        if kind == "delay":
            # plain wait step: the scheduler already paused for
            # ict_waits[r] ms before this call (see _run_step_body), so
            # the row just reports PASS with no measured value - it must
            # stay ahead of the rack.measure_row path below
            self._put("ict", r, StepStatus.PASS, None)
            return

        if kind == "op":
            op_type = str((params or {}).get("type") or "")
            if op_type == "daq_ai_start":
                self._exec_rail_start(r)
                return
            if op_type == "daq_ai_end":
                self._exec_rail_end(r)
                return
            status = self._run_op(
                "ICT", name, params,
                getattr(self, "_op_interactive", True))
            self._put("ict", r, op_verdict_status(status),
                      None if status == "Done"
                      else getattr(self, "_last_op_error", None))
            return

        if kind in ("MessageOK", "MessageYesNo", "MessageGoStop",
                    "Message"):
            # M48: the plain operator-dialog kinds are STANDARD steps, so
            # an ICT sequence may carry them too (same semantics as the
            # FCT rows; the operator answer drives the DUT console).
            # v2-15 C: the collapsed single "Message" kind defaults to the
            # GoStop dialog unless a dialog_style param says otherwise.
            if kind == "Message":
                kind = {"ok": "MessageOK", "yesno": "MessageYesNo"}.get(
                    str((params or {}).get("dialog_style") or ""),
                    "MessageGoStop")
            if not getattr(self, "_op_interactive", True):
                env._log(f"ICT {name}: operator message simulated -> PASS")
                self._put("ict", r, StepStatus.PASS)
                return
            answer = env._fct_message_dialog(kind, name)
            verdict = self._fct_message_action(kind, name, answer,
                                               params or {}, tag="ICT")
            self._put("ict", r,
                      StepStatus.PASS if verdict == "PASS"
                      else StepStatus.FAIL)
            return

        # ------------------------------------------------ measurement rows
        gw = getattr(env, "gateway", None)
        if env.rack is not None:
            force = "FAIL" if r in env.ict_sim_fail else None
            m = env.rack.measure_row(kind, name, unit, lo, hi, force=force)
            for line in m.lines:
                env._log(f"ICT {name}: {line}")
            if m.verdict == "Error":
                self._put("ict", r, StepStatus.ERROR, m.text)
                env._instrument_error(meas_instrument_abbr(kind, name))
            elif m.verdict == "TBD":
                # v2-9c: measured but no limit - yellow, never FAIL.
                self._put("ict", r, StepStatus.TBD, m.text)
            else:
                self._put("ict", r, StepStatus.PASS
                          if m.verdict == "PASS" else StepStatus.FAIL,
                          m.text)
            return
        if gw is not None:
            force = "FAIL" if r in env.ict_sim_fail else None
            out = gw.measure_row(kind, name, unit, lo, hi, force=force)
            for line in out.lines:
                env._log(f"ICT {name}: {line}")
            if out.verdict == "Error":
                # surface the instrument reason (not connected / open
                # failure / config error) in the row detail too
                detail = out.text or " | ".join(out.lines)
                self._put("ict", r, StepStatus.ERROR, detail)
                env._instrument_error(meas_instrument_abbr(kind, name))
            elif out.verdict == "TBD":
                # v2-9c: measured but no limit - yellow, never FAIL.
                self._put("ict", r, StepStatus.TBD, out.text)
            else:
                self._put("ict", r, StepStatus.PASS
                          if out.verdict == "PASS" else StepStatus.FAIL,
                          out.text)
            return

        # Real mode with no instrument backend: NEVER simulate.  An
        # unconnected instrument is an equipment fault -> Error (the
        # Overall Flow stop policies then apply).  The legacy dice-roll
        # placeholder below is reachable in Virtual mode only.
        if not getattr(env, "virtual_mode", False):
            abbr = meas_instrument_abbr(kind, name)
            self._put("ict", r, StepStatus.ERROR,
                      f"instrument not connected (Real mode): {abbr}")
            env._instrument_error(abbr)
            env._log(f"ICT {name}: no instrument gateway connected "
                     f"(Real mode) - {abbr} not connected -> Error")
            return
        if r in env.ict_sim_fail:
            if is_impedance_short(step):
                self._put("ict", r, StepStatus.FAIL, "0.62")
                env._log(f"ICT {name}: 0.62 OHM below 1.5 OHM (short "
                         f"risk) -> FAIL")
            else:
                self._put("ict", r, StepStatus.FAIL)
                env._log(f"ICT {name}: {measured} {unit} out of limit "
                         f"({lo}..{hi}) -> FAIL")
            return
        fault = env._virtual_fault_roll()
        if fault == "Error":
            self._put("ict", r, StepStatus.ERROR)
            env._instrument_error("DAQM")
            env._log(f"ICT {name}: random equipment / serial fault "
                     f"(virtual) -> Error")
        elif fault == "FAIL":
            self._put("ict", r, StepStatus.FAIL)
            env._log(f"ICT {name}: {measured} {unit} out of limit "
                     f"({lo}..{hi}) (virtual fail) -> FAIL")
        else:
            self._put("ict", r, StepStatus.PASS)
            env._log(f"ICT {name}: {measured} {unit} "
                     f"(threshold {lo}..{hi}) -> PASS")

    def _exec_rail_start(self, r: int) -> None:
        """v2-9b: arm the rails capture before the power step.

        Takes no measurement and touches nothing else - it only fixes
        the capture window and raises the armed flag."""
        env = self.env
        name = env.ict_steps[r][1]
        params = dict(env.ict_steps[r][6] or {}) \
            if len(env.ict_steps[r]) > 6 else {}
        if self._rails_armed:
            self._put("ict", r, StepStatus.ERROR, "Rails capture already armed")
            env._log(f"ICT {name}: Rails capture already armed -> Error")
            return
        rate = int(params.get("rate_hz", env.cap_rate) or env.cap_rate)
        window_ms = float(params.get("window_ms", 1000) or 0.0)
        lead_ms = float(params.get("arm_lead_ms", 0) or 0.0)
        env.cap_rate = rate
        env.cap_lead = lead_ms / 1000.0
        env.cap_start = -(lead_ms / 1000.0)
        env.cap_end = (window_ms - lead_ms) / 1000.0
        self._rails_armed = True
        self._put("ict", r, StepStatus.DONE)
        env._log(f"ICT {name}: rails capture armed ({rate} Hz, "
                 f"{window_ms:g} ms window) -> Done")

    def _exec_rail_end(self, r: int) -> None:
        """v2-9b: close the rails capture and RECORD it.

        This is not a test: the CSV / AI review / plot are information
        for the design engineer, so a completed start/end operation
        reports Done (and an unarmed/failed acquisition reports Error);
        the rollup never counts either as PASS/FAIL."""
        env = self.env
        name = env.ict_steps[r][1]
        if not self._rails_armed:
            reason = "DAQ AI capture is not armed - add the DAQ AI Start step"
            self._put("ict", r, StepStatus.ERROR, reason)
            env._log(f"ICT {name}: {reason} -> Error")
            return
        self._rails_armed = False
        if not env.rails:
            self._put("ict", r, StepStatus.ERROR)
            env._instrument_error("DAQ")
            env._log(f"ICT {name}: no rails defined (load a project "
                     f"YAML first) -> Error")
            return
        force = "FAIL" if r in env.ict_sim_fail else None
        if env.rack is not None:
            frac, volts, anomaly = env.rack.capture_rails(
                env.rails, env.cap_start, env.cap_end, env.cap_rate,
                force=force)
            if anomaly == "error":
                self._put("ict", r, StepStatus.ERROR)
                env._instrument_error("DAQ")
                env._log(f"ICT {name}: U2355A AI acquisition error "
                         f"(virtual) -> Error")
                return
            rail_samples, rail_volts = frac, volts
        elif getattr(env, "gateway", None) is not None:
            # Real mode: acquire through the connected U2355A (the
            # gateway maps DriverUnavailable to "error" and keeps the
            # reason in last_error)
            frac, volts, anomaly = env.gateway.capture_rails(
                env.rails, env.cap_start, env.cap_end, env.cap_rate,
                force=force)
            if anomaly == "error":
                reason = (getattr(env.gateway, "last_error", "")
                          or "acquisition failed")
                self._put("ict", r, StepStatus.ERROR, reason)
                env._instrument_error("DAQ")
                env._log(f"ICT {name}: U2355A AI acquisition error "
                         f"(Real mode): {reason} -> Error")
                return
            rail_samples, rail_volts = frac, volts
        elif not getattr(env, "virtual_mode", False):
            self._put("ict", r, StepStatus.ERROR,
                      "instrument not connected (Real mode)")
            env._instrument_error("DAQ")
            env._log(f"ICT {name}: no instrument gateway connected "
                     f"(Real mode) -> Error")
            return
        else:
            rail_samples, rail_volts = env._generate_rail_samples()
            anomaly = None
        plot_cache = env._rail_plot_data(rail_samples)
        tag = " (virtual)" if env.virtual_mode else ""
        if env.csv_export:
            path = env._write_csv(rail_samples, rail_volts)
            # grade the CURRENT capture (page state is stored below)
            review = ai_wave_review(env.rails, rail_samples,
                                    env.cap_start, env.cap_end,
                                    env.cap_rate, env.virtual_mode)
            rpath = path.with_name(path.stem + "_ai_review.txt")
            try:
                rpath.write_text(review, encoding="utf-8")
                saved = (f"CSV saved ({path.name}), "
                         f"AI review ({rpath.name})")
            except OSError:
                saved = f"CSV saved ({path.name}), AI review save failed"
        else:
            path = None
            review = ai_wave_review(env.rails, rail_samples,
                                    env.cap_start, env.cap_end,
                                    env.cap_rate, env.virtual_mode)
            saved = "display only, CSV export off"
        env._store_rail_capture(rail_samples, rail_volts, plot_cache,
                                path, review)
        n = len(env.rails)
        # the Measured cell shows the capture summary (was blank)
        measured_text = f"{n} rails{tag}"
        self._put("ict", r, StepStatus.DONE, measured_text)
        if anomaly:
            env._log(f"ICT {name}: {n} rails captured{tag}, {saved}; "
                     f"AI review flags '{anomaly}' (abnormal waveform) "
                     f"-> Done")
        else:
            env._log(f"ICT {name}: {n} rails captured{tag}, {saved} "
                     f"-> Done")

    # ------------------------------------------------------ FCT staging
    def _exec_fct_row(self, r: int, interactive: bool = True) -> None:
        """Execute one FCT test case row.

        interactive=True (Run button): the MessageOK / MessageYesNo /
        MessageGoStop methods pop a modal operator dialog and the
        operator's answer judges the row.  interactive=False (Run Demo
        / smoke test): the operator answer is simulated (PASS); the
        sim-fail context-menu hook and the Virtual fault injection
        still apply.  Real mode routes WIFI / Bluetooth rows through
        the optional RF test drivers (gateway)."""
        env = self.env
        env._highlight_step("fct", r)
        t0 = time.monotonic()
        name = env.fct_rows[r] if r < len(env.fct_rows) else ""
        kind = (env.fct_kinds[r] if r < len(env.fct_kinds) else "")
        # B4: a published fct_build step travels in op_params.fct_step
        # -> route the row to the fct_exec executor (Virtual-verifiable)
        marker = (env.fct_op_params[r] or {}).get("fct_step") \
            if r < len(env.fct_op_params) else None
        if marker:
            self._exec_fct_b3(r, name, marker, t0, interactive)
            return
        if kind == "op":
            # standard operation step: move fixture / PSU state, log
            # every sub-action, Done / Fail / Ignore or Error
            params = dict((env.fct_op_params[r]
                           if r < len(env.fct_op_params) else None) or {})
            # M78-1: the published case row's timeout_ms is the op's
            # declared budget - hand it to the op runner (the network
            # ops then clamp every internal stage by it).
            from .sequence import resolve_step_budget
            case_ms = (env.fct_timeouts[r]
                       if r < len(env.fct_timeouts) else None)
            if case_ms not in (None, ""):
                budget, source, _warn = resolve_step_budget(
                    {"op_params": params, "timeout_ms": case_ms},
                    op=True, log=env._log)
                params.setdefault("timeout_s", float(budget))
                env._log(f"FCT {name}: budget {float(budget):g}s "
                         f"(source {source})")
            verdict = self._run_op("FCT", name, params, interactive)
            status = op_verdict_status(verdict)
            self._put("fct", r, status,
                      None if verdict == "Done" else self._last_op_error,
                      time.monotonic() - t0)
            return
        verdict = None
        if r in env.fct_sim_fail:
            verdict = "FAIL"
            env._log(f"FCT {name}: expected pass marker not found -> FAIL")
        elif interactive and kind in ("WIFI", "Bluetooth"):
            # M160: legacy marker-less RF rows route through the SAME
            # EXTERNAL_TOOL + fct_rf path as every authored Wifi /
            # Bluetooth step (rf_adapters: Host-as-iperf-server,
            # DUT-as-client).  The old reversed drivers are gone.
            family = "wifi" if kind == "WIFI" else "bluetooth"
            cfg = dict((env.fct_op_params[r]
                        if r < len(env.fct_op_params) else None) or {})
            rf = cfg.get("fct_rf") or {}
            if not isinstance(rf, dict) or not rf:
                # legacy row config (ssid / target_ip / limits) -> the
                # fct_rf shape the adapters understand
                limits = dict(cfg.get("limits") or {})
                if family == "wifi" and (cfg.get("ssid")
                                         or cfg.get("target_ip")):
                    rf = {
                        "mode": ("full_stack" if cfg.get("target_ip")
                                 else "rssi_only"),
                        "ssid": str(cfg.get("ssid") or ""),
                        "expected_ssid": str(cfg.get("ssid") or ""),
                        "password": str(cfg.get("password") or ""),
                        "ssid_password": str(cfg.get("password") or ""),
                        "ap_ip": str(cfg.get("target_ip") or ""),
                        "rssi_min": int(limits.get("min_rssi_dbm", -70)),
                        "ping_count": 4, "iperf3": False,
                        "any_reply": True}
                elif family == "bluetooth" and cfg.get("mac"):
                    rf = {"mode": "rssi_only",
                          "expected_name": str(cfg.get("mac")),
                          "rssi_min": int(limits.get("min_rssi_dbm", -70))}
            if not isinstance(rf, dict) or not rf:
                verdict = "ERROR"
                env._log(
                    f"FCT {name}: '{kind}' row carries no fct_rf config — "
                    "rebuild the row in the FCT builder (Wifi / Bluetooth)")
            else:
                from ..gui.yamlbuild.fct_build import FctStep
                step = FctStep(
                    name=name,
                    category=("Wifi" if family == "wifi" else "Bluetooth"),
                    type=("scan" if family == "wifi" else "rssi"),
                    channel=str(cfg.get("channel") or ""),
                    timeout_s=float(cfg.get("timeout_s") or 30.0),
                    params={"tool_family": family, "fct_rf": dict(rf)})
                self._exec_fct_b3(r, name, step.to_dict(), t0, interactive)
                return
        elif interactive and kind in CONSOLE_KINDS:
            # console methods run against the connected serial channel
            # (a REAL DUT console when one is connected - Virtual mode
            # never virtualises FCT, only the ICT instruments)
            self._exec_fct_console(r, kind, name, t0)
            return
        elif interactive and kind in MESSAGE_CONSOLE_KINDS:
            # Console-domain operator dialog (user direction 2026-10-18):
            # WAIT the expected message from the Console channel first,
            # then notify the operator - MessageOKtoConsole is a
            # non-blocking notice with NO command, MessageGoStoptoConsole
            # / MessageYesNotoConsole are modal and send y / n.
            self._exec_fct_console_message(r, kind, name, t0)
            return
        elif interactive and kind in ("MessageOK", "MessageYesNo",
                                      "MessageGoStop"):
            # user direction 2026-10-14 - the operator answer drives the
            # console: YesNo sends y / n (step PASSes either way),
            # GoStop sends y (PASS, continue) or n (FAIL + the run
            # stops), MessageOK does nothing but acknowledge.  The
            # payloads travel in op_params (send_yes / send_no).
            cfg = (env.fct_op_params[r]
                   if r < len(env.fct_op_params) else None) or {}
            answer = env._fct_message_dialog(
                kind, name,
                timeout_s=float(cfg.get("message_timeout_s") or 0.0))
            verdict = self._fct_message_action(kind, name, answer, cfg)
        if verdict is None and kind in ("SerialPush", "SerialPull"):
            env._log(f"FCT {name}: '{kind}' row "
                     "carries no serial transfer parameters - "
                     "nothing transferred")
            verdict = "ERROR"
        if verdict is None:
            # FCT is always real: no virtual fault roll here
            verdict = "Done" if kind in (
                "MessageOK", "MessageYesNo", "MessageGoStop") else "PASS"
            if kind in ("MessageOK", "MessageYesNo", "MessageGoStop"):
                env._log(f"FCT {name}: operator confirmed -> Done")
            else:
                env._log(f"FCT {name}: operator confirmed PASS")
        self._put("fct", r,
                  StepStatus.DONE if str(verdict).upper() == "DONE"
                  else StepStatus.PASS if verdict == "PASS"
                  else StepStatus.FAIL if verdict == "FAIL"
                  else StepStatus.ERROR,
                  None, time.monotonic() - t0)

    def _fct_message_send(self, payload: str, name: str, channel: str = "",
                          kind: str = "") -> None:
        """Send one operator-answer payload to the row's OWN console
        channel (M83/C8: no "first connected serial" guess any more).

        The payload is written verbatim through ``console_line()`` (one
        ``\n``, no ``\\r``), exactly like an operator typing it.  A row
        without a connected channel logs an honest drop line and never
        downgrades to another port."""
        prefix = f"{kind}: " if kind else ""
        text = str(payload or "")
        if not text:
            self.env._log(f"{prefix}send payload is empty — nothing sent")
            return
        mc = getattr(self.env, "multi_console", None)
        if mc is None or not str(channel or ""):
            self.env._log(f"{prefix}no console channel on the row — "
                          f"payload {text!r} NOT sent")
            return
        connected = getattr(mc, "channel_connected", None)
        if callable(connected) and not connected(channel):
            self.env._log(f"{prefix}channel '{channel}' is not connected — "
                          f"payload {text!r} NOT sent")
            return
        # ONE '\n' terminator, no leading byte (M22h): a pty with
        # ICRNL turns "\r\n" into two line breaks and the DUT's next
        # input() would consume the empty one.
        from .fct_exec import console_line
        mc.write_to_channel(channel, console_line(text).encode("utf-8"))
        self.env._log(f"{prefix}sent {text!r} to {channel}")

    def _fct_message_action(self, kind: str, name: str, answer: str,
                            cfg: dict, tag: str = "FCT",
                            channel: str = "", stop_run: bool = True) -> str:
        """M83/C8 semantics for the six Message kinds.

        A PLAIN kind (MessageOK / MessageYesNo / MessageGoStop) never
        writes to a console.  A ``*toConsole`` kind writes ``send_yes``
        on Yes / GO, ``send_no`` on No / STOP and ``send_ok`` (default
        ``ok``) on OK, to the row's own ``channel``.

        - MessageOK(*toConsole): DONE, run continues.
        - MessageYesNo(*toConsole): Yes DONE; No FAIL (run continues);
          timeout FAIL.
        - MessageGoStop(*toConsole): GO DONE; STOP FAIL + run stops;
          timeout FAIL + run stops.  These are structure steps, not DUT
          tests; only a negative operator decision / timeout fails.

        ``tag`` is the log prefix ("FCT" by default; "ICT" for the
        STANDARD message rows an ICT sequence may carry - M48, whose
        semantics are out of M83 scope and stay unchanged).

        Returns the row verdict ("DONE" / "FAIL"; ICT keeps "PASS")."""
        env = self.env
        from .fct_test_config import kind_writes_console, \
            normalize_message_kind
        kind = normalize_message_kind(kind)
        send_yes = str(cfg.get("send_yes") or "y")
        send_no = str(cfg.get("send_no") or "n")
        send_ok = str(cfg.get("send_ok")
                      if cfg.get("send_ok") is not None else "\n")
        writes = (tag == "FCT") and kind_writes_console(kind)
        base = (kind[:-len("toConsole")] if str(kind).endswith("toConsole")
                else str(kind))
        if tag != "FCT":
            # ICT rows (M48) keep their pre-M83 semantics verbatim.
            if base == "MessageOK":
                env._log(f"{tag} {name}: operator OK -> PASS")
                return "PASS"
            if base == "MessageYesNo":
                if answer == "timeout":
                    env._log(f"{tag} {name}: operator timeout -> FAIL")
                    return "FAIL"
                env._log(f"{tag} {name}: operator "
                         f"{answer.capitalize()} -> PASS")
                return "PASS"
            if answer == "timeout":
                env._log(f"{tag} {name}: operator timeout -> FAIL")
                return "FAIL"
            if answer == "go":
                env._log(f"{tag} {name}: operator GO -> PASS")
                return "PASS"
            env._log(f"{tag} {name}: operator STOP -> FAIL (run stops)")
            self.abort(trigger="operator")
            return "FAIL"
        if base == "MessageOK":
            if writes:
                self._fct_message_send(send_ok, name, channel, kind)
            env._log(f"{tag} {name}: operator OK -> Done")
            return "DONE"
        if base == "MessageYesNo":
            if answer == "timeout":
                env._log(f"{tag} {name}: operator timeout -> FAIL")
                return "FAIL"
            if answer == "yes":
                if writes:
                    self._fct_message_send(send_yes, name, channel, kind)
                env._log(f"{tag} {name}: operator Yes -> Done")
                return "DONE"
            if writes:
                self._fct_message_send(send_no, name, channel, kind)
            env._log(f"{tag} {name}: operator No -> FAIL")
            return "FAIL"                    # FAIL, run continues
        # MessageGoStop / MessageGoStoptoConsole
        if answer == "timeout":
            env._log(f"{tag} {name}: operator timeout -> FAIL (run stops)")
            if stop_run:
                self.abort(trigger="operator")
            return "FAIL"
        if answer == "go":
            if writes:
                self._fct_message_send(send_yes, name, channel, kind)
            env._log(f"{tag} {name}: operator GO -> Done")
            return "DONE"
        if writes:
            self._fct_message_send(send_no, name, channel, kind)
        env._log(f"{tag} {name}: operator STOP -> FAIL (run stops)")
        if stop_run:
            # operator-style abort - flagged teardown rows still run
            self.abort(trigger="operator")
        return "FAIL"

    # ------------------------------------------- M77-4 SSH channel auto-bind
    def _gui_guard(self, step, tool_path: str) -> str:
        """Ask the runtime page how to handle an already-open third-party
        GUI.  MTK never closes it; the operator decides."""
        handler = getattr(self.env, "_fct_gui_guard_dialog", None)
        if not callable(handler):
            return "continue"
        return str(handler(step, tool_path) or "continue")

    def _flash_verdict(self, step) -> bool:
        """Formal FCT GUI flash: wait for the operator's PASS / FAIL."""
        handler = getattr(self.env, "_fct_flash_verdict_dialog", None)
        if not callable(handler):
            return False
        return str(handler(step) or "fail").strip().lower() == "pass"

    def _equipment_node(self) -> dict:
        """The live project Equipment node ({} when headless)."""
        env = self.env
        try:
            win = env.window() if callable(
                getattr(env, "window", None)) else None
            page = getattr(win, "equipment_page", None)
            configs = getattr(page, "configs", None)
            if not configs:
                return {}
            from ..project_config import _equipment_to_yaml
            return _equipment_to_yaml(configs) or {}
        except Exception:                     # noqa: BLE001 - headless
            return {}

    def _flash_tool_path(self) -> str:
        """M83/C12: the Equipment "HOST PC ▸ Flash Tool Path"."""
        node = self._equipment_node()
        host = (node.get("host") or {})
        return str((host.get("params") or {}).get("flash_tool") or "").strip()

    def _equipment_ssh(self) -> dict:
        """``equipment.dut.ssh`` values from the live Equipment page.

        Headless runs / no window return {} (the auto-bind then relies
        on ``fct_dut_ip`` and an empty root password)."""
        return dict((self._equipment_node().get("dut") or {}).get("ssh") or {})

    def _fct_ssh_endpoint(self, step) -> dict:
        """Resolve the SSH endpoint for one SFTP row (M77-4).

        A console SSH endpoint on the step wins verbatim.  Otherwise
        ``equipment.dut.ssh.ip`` is used when set, else ``fct_dut_ip``
        (the Wi-Fi address produced by the Wi-Fi connect step).  Never
        a hard-coded address."""
        params = step.params or {}
        explicit = str(params.get("ssh_host") or "").strip()
        eq = self._equipment_ssh()
        user = str(params.get("ssh_username")
                   or eq.get("username") or "root")
        if explicit:
            return {"host": explicit, "username": user,
                    "password": None,
                    "source": "console ssh endpoint"}
        eq_ip = str(eq.get("ip") or "").strip()
        if eq_ip:
            host, source = eq_ip, "equipment.dut.ssh.ip"
        else:
            host = str(getattr(self.env, "fct_dut_ip", "") or "").strip()
            source = "fct_dut_ip over Wi-Fi"
        return {"host": host, "username": user,
                "password": str(eq.get("password") or ""),
                "source": source}

    def _bind_fct_ssh(self, step, ctx, name: str) -> bool:
        """Auto-bind the ``ssh`` channel for an SFTP row (M77-4).

        Failure reasons are stored on the step (``ssh_bind_error``) so
        the executor reports them verbatim; never falls back to serial."""
        endpoint = self._fct_ssh_endpoint(step)
        if not endpoint["host"]:
            step.params["ssh_bind_error"] = (
                "no DUT Wi-Fi IP; run the Wi-Fi connect step before SFTP")
            self.env._log(f"FCT {name}: {step.params['ssh_bind_error']}")
            return False
        from .fct_exec import bind_sftp_channel
        try:
            bind_sftp_channel(step, ctx, endpoint=endpoint)
        except Exception as exc:              # noqa: BLE001 - auth/net
            step.params["ssh_bind_error"] = (
                f"ssh channel open failed: {exc}")
            self.env._log(f"FCT {name}: {step.params['ssh_bind_error']}")
            return False
        self.env._log(
            f"SSH channel auto-bound to {endpoint['host']}:22 "
            f"(source: {endpoint['source']})")
        return True

    def _fct_run_vars(self, env) -> dict:
        """M200: static run variables from Station Resource and Console.

        Station Resource supplies Host IP, AP credentials and DUT
        identity.  Test Work Flow Console supplies the runtime serial
        ports (``ser1`` ... ``ser4``); those ports stay out of the
        project YAML.  The table is frozen at the first FCT step of a
        run and never carries per-board dynamic values.
        """
        cached = getattr(self, "_fct_vars_cache", None)
        if cached is not None:
            return dict(cached)
        provider = getattr(env, "equipment_configs_provider", None)
        equipment = {}
        if callable(provider):
            try:
                equipment = dict(provider() or {})
            except Exception:                 # noqa: BLE001 - headless
                equipment = {}
        if not equipment:
            rack = getattr(env, "_rack_configs", None)
            if callable(rack):
                try:
                    equipment = dict(rack() or {})
                except Exception:             # noqa: BLE001 - headless
                    equipment = {}
        console_cfg = {}
        serial_ports = {}
        console = getattr(env, "multi_console", None)
        channels = getattr(console, "channels", None)
        if isinstance(channels, dict):
            for key, record in channels.items():
                if not isinstance(record, dict):
                    continue
                if record.get("kind") == "serial":
                    port = str(record.get("runtime_port") or "")
                    if port:
                        serial_ports[str(key)] = port
                    continue
                if record.get("kind") == "ssh":
                    params = dict(record.get("params") or {})
                    console_cfg = {
                        "ssh_host": str(params.get("host") or ""),
                        "ssh_username": str(params.get("username") or ""),
                    }
        values = build_static_variables(equipment=equipment,
                                       console=console_cfg,
                                       serial_ports=serial_ports)
        if self is not None:
            self._fct_vars_cache = dict(values)
        return values

    def _exec_fct_b3(self, r: int, name: str, marker: dict,
                     t0: float, interactive: bool) -> None:
        """Execute one published fct_build step (B4 §2): the four step
        types run through the fct_exec executor with the keyword
        tables; GUI_CONFIRM answers via the operator dialog
        (interactive) or a simulated GO (run_demo / smoke)."""
        from ..gui.yamlbuild.fct_build import FctStep
        from .step_types import (
            CATEGORY_CONSOLE,
            CATEGORY_EXTERNAL_GUI,
            CATEGORY_MESSAGE,
            CATEGORY_OPERATION,
            CATEGORY_TRANSFER,
        )
        from .fct_channels import ConsoleBufferChannel, VirtualFctChannel
        from .fct_exec import (
            VERDICT_DONE,
            VERDICT_ERROR,
            VERDICT_FAIL,
            VERDICT_PASS,
            VERDICT_SKIP,
            VERDICT_WARN,
            FctContext,
            bind_sftp_channel,
            execute_fct_step,
        )
        env = self.env
        _stop_flag = {"stop": False}   # GoStop STOP -> the run stops
        step = FctStep.from_dict(marker)
        _equipment_flash = self._flash_tool_path()
        if step.params.get("firmware_item_id"):
            # A Node 03 GUI item is item-driven; refresh its GUI path
            # from Equipment so a stale published copy never launches
            # an old executable.  A blank Equipment path keeps the
            # item's own path.
            if _equipment_flash:
                _item = dict(step.params.get("firmware_item") or {})
                _gui = dict(_item.get("gui") or {})
                _gui["tool_path"] = _equipment_flash
                _item["gui"] = _gui
                step.params["firmware_item"] = _item
        if "flash_gui_prompt" in step.params or \
                "flash_gui_path" in step.params:
            # M83/C12: an imported Node 03 GUI item, or a row with a
            # blank tool path, resolves its executable from the
            # Equipment "HOST PC ▸ Flash Tool Path" at RUN time.  A
            # hand-written non-blank path in Node 06 is kept.
            step.params["flash_gui_path"] = resolve_flash_tool_path(
                step.params, _equipment_flash)
        # M78-1: resolve the ONE budget from the published case row
        # (fct_step.timeout_s / case timeout_ms / op params) and make it
        # the executor's truth; a conflicting pair warns once.  Operator
        # gates keep their documented "wait forever" semantics - only
        # their console-message wait stage is time-bounded.
        from .sequence import resolve_step_budget
        _case_ms = (getattr(env, "fct_timeouts", [])[r]
                    if r < len(getattr(env, "fct_timeouts", [])) else None)
        _p = step.params or {}
        _human_gate = (
            (step.category in (CATEGORY_MESSAGE, CATEGORY_EXTERNAL_GUI)
             and not _p.get("op"))
            or (step.category == CATEGORY_OPERATION
                and not _p.get("op") and _p.get("style") is not None)
            or (step.category in (CATEGORY_CONSOLE, CATEGORY_TRANSFER)
                and not step.channel and not _p.get("fct_console")))
        if _human_gate:
            budget_s, budget_source = 0.0, "human gate (wait forever)"
        elif float(step.timeout_s or 0.0) <= 0 \
                and _case_ms in (None, "", 1000):
            # an explicit "no timeout" marker with only the emitter's
            # synthetic 1 s case value keeps the documented unlimited
            # semantics (a real positive row budget always wins instead)
            budget_s, budget_source = 0.0, "no timeout (marker 0)"
        else:
            budget_s, budget_source, _warn = resolve_step_budget(
                {"timeout_s": step.timeout_s, "timeout_ms": _case_ms,
                 "op_params": dict(_p), "params": dict(_p)},
                op=bool(_p.get("op")), log=env._log)
        step.timeout_s = float(budget_s)
        step.params["__budget_source"] = budget_source
        if step.params.get("op"):
            # the standard-op runner reads timeout_s from the op params
            step.params.setdefault("timeout_s", float(budget_s))
        station, user = "", ""
        try:
            from ..gui import identity
            station, user = (identity.get_station_id(),
                             identity.get_user())
        except Exception:                    # noqa: BLE001 - headless
            pass
        def _project_base():
            getter = getattr(env, "product_info", None)
            if callable(getter):
                try:
                    return str(getter().get("part", "") or "")
                except Exception:                 # noqa: BLE001 - headless
                    return ""
            return ""

        def _progress_factory(title):
            # foreground modal bar for the long serial asset deploy
            from ..gui.progress_dialog import busy_progress
            owner = env if hasattr(env, "isWidgetType") else None
            return busy_progress(owner, str(title))

        ctx = FctContext(station_id=station, user=user,
                         log_sink=env._log,
                         run_op=lambda op_name, op_params:
                         self._run_op("FCT", op_name, op_params,
                                      interactive),
                         keyword_pass=list(getattr(
                             env, "fct_keyword_pass", ()) or ()),
                         keyword_fail=list(getattr(
                             env, "fct_keyword_fail", ()) or ()),
                         dut_report=str(getattr(env, "run_dir", None)
                                        or dut_folder()),
                         project_base=_project_base(),
                         plan_dir=_env_plan_dir(env),
                         progress_factory=_progress_factory,
                         pulled_files=self.run_pulled_files,
                         watchdog_s=self._watchdog_s,
                         firmware=dict(getattr(env, "firmware_config",
                                              None) or {}),
                         flash_logs=self.firmware_flash_logs,
                         gui_guard=self._gui_guard if interactive else None,
                         flash_verdict=(self._flash_verdict
                                        if interactive else None),
                         rf_demo=bool(getattr(env, "rf_demo", False)),
                         run_vars=self._fct_run_vars(env))
        # M238: share THIS run's parsed fat.py Summary with the read-out
        # rows (a per-context dict would always be empty there).
        ctx.fat_cache = self.fat_cache
        ch_key = step.channel
        if str(step.params.get("kind") or "") in ("sftp_put", "sftp_get"):
            # M41: a network setup step that emitted a DIFFERENT DUT IP
            # only warns - the console SSH DUT IP stays authoritative
            self._warn_dut_ip_mismatch(
                name, str(getattr(env, "fct_dut_ip", "") or ""),
                str(step.params.get("ssh_host") or "").strip(),
                "Emitted DUT IP")
            # M27 P8: SFTP rows run over an SSH channel built from the
            # console's ssh endpoint (carried on the step).  The
            # credential layer supplies the password - never the YAML.
            # A connect failure leaves the channel unbound so the
            # executor reports a clean ERROR (no serial fallback).
            try:
                if str(step.params.get("ssh_host") or "").strip():
                    # a Console-panel SSH endpoint wins verbatim
                    bound = bind_sftp_channel(step, ctx)
                    if not bound:
                        env._log(
                            f"FCT {name}: no ssh_host on the sftp step - "
                            "cannot open an SFTP channel")
                else:
                    # M77-4: auto-bind to the DUT Wi-Fi address
                    bound = self._bind_fct_ssh(step, ctx, name)
            except Exception as exc:       # noqa: BLE001 - auth/net
                step.params["ssh_bind_error"] = (
                    f"ssh channel open failed: {exc}")
                env._log(f"FCT {name}: {step.params['ssh_bind_error']}")
        elif ch_key:
            mc = getattr(env, "multi_console", None)
            worker = (mc.channels.get(ch_key, {}).get("worker")
                      if mc is not None else None)
            if (worker is None and mc is not None and mc.channels
                    and not getattr(env, "virtual_mode", False)):
                # M83: NO silent fallback - a row bound to a channel key
                # that is not open is an ERROR, not a guess.  Virtual mode
                # keeps its injectable stand-in channel (no hardware).
                reason = (f"console channel '{ch_key}' is not open — "
                          f"add/connect it in the Console panel")
                env._log(f"FCT {name}: {reason}")
                self._put("fct", r, StepStatus.ERROR, None,
                          time.monotonic() - t0)
                return
            if worker is not None:
                # P3-B5: the multi-console buffer adapter - writes go
                # through the SerialWorker transport, reads consume the
                # console read buffer (SerialWorker has no send/pop API).
                # pump = the GUI event loop: the RX reaches the buffer
                # via queued signals, a blocking capture loop must pump
                try:
                    from PySide6.QtWidgets import QApplication
                    pump = QApplication.processEvents
                except Exception:             # noqa: BLE001 - headless
                    pump = None
                # M78-4: a channel attached mid-run starts at the byte
                # count it already holds; a channel present at Run start
                # was cleared and pinned to 0 there.
                if ch_key not in self.run_start_offsets:
                    self.run_start_offsets[ch_key] = len(
                        mc.get_read_buffer(ch_key))
                ctx.channels[ch_key] = ConsoleBufferChannel(
                    mc, ch_key, pump=pump,
                    start_offset=self.run_start_offsets[ch_key])
            else:
                # Virtual: a fresh injectable channel stands in for the
                # real transport (Virtual mode verifiable, no hardware);
                # page-level fct_virtual_script pre-feeds output lines
                # (tests / scripted Virtual runs)
                ch = VirtualFctChannel()
                for line in getattr(env, "fct_virtual_script",
                                    {}).get(ch_key, []):
                    ch.inject_output(line)
                ctx.channels[ch_key] = ch
        if (step.category == CATEGORY_MESSAGE
                and step.params.get("console_dialog")):
            # Console-domain operator dialog: fct_exec waits the expected
            # console message first (fct_exec._console_dialog), then
            # calls this hook.  M83/C8: the SIX-kind label travels in
            # params["message_kind"]; only the *toConsole kinds write to
            # the row's own channel, plain kinds never do.
            _ck = str(step.params.get("message_kind") or "")
            if _ck:
                from .fct_test_config import normalize_message_kind
                _ck = normalize_message_kind(_ck)
            if not _ck:
                _style = str(step.params.get("style") or "")
                _ck = {"ok": "MessageOKtoConsole",
                       "yesno": "MessageYesNotoConsole"}.get(
                    _style, "MessageGoStoptoConsole")
            _ct = str(step.params.get("message")
                      or f"Confirm: {step.name}")
            _ctm = float(step.params.get("message_timeout_s") or 0.0)
            _chan = str(step.channel or "")
            _cfg = {"send_yes": str(step.params.get("send_yes") or "y"),
                    "send_no": str(step.params.get("send_no") or "n"),
                    "send_ok": str(step.params.get("send_ok")
                                   if step.params.get("send_ok") is not None
                                   else "\n")}

            def _ask(_s, _k=_ck, _t=_ct, _m=_ctm, _c=_chan, _cfg=_cfg):
                if not interactive:
                    env._log("human answer GO (simulated)")
                    return True
                if _k == "MessageOKtoConsole":
                    self._fct_message_notice(_t)
                    self._fct_message_send(_cfg["send_ok"], _t, _c, _k)
                    return True
                answer = env._fct_message_dialog(_k, _t, timeout_s=_m)
                verdict = self._fct_message_action(
                    _k, _t, str(answer).lower(), dict(_cfg), channel=_c,
                    stop_run=False)
                if verdict == "FAIL" and _k == "MessageGoStoptoConsole":
                    # STOP / timeout: the run stops after this step
                    _stop_flag["stop"] = True
                return verdict in ("PASS", "DONE")
            ctx.human_confirm = _ask
        elif step.category in (CATEGORY_MESSAGE, CATEGORY_EXTERNAL_GUI) \
                or step.params.get("confirm") \
                or (step.category == CATEGORY_OPERATION
                    and not step.params.get("op")
                    and step.params.get("style") is not None):
            if interactive:
                # plain operator dialog: the M83/C8 invariant - a plain
                # Message kind NEVER writes to any console
                # M160: ExternalGui owns its own verdict dialog -
                # flash -> Go / Stop, test -> Yes / No; a negative
                # answer FAILs and aborts the run immediately (no
                # on_fail fallback).
                _external = step.category == CATEGORY_EXTERNAL_GUI
                if _external:
                    _kind = ("MessageGoStop" if step.type == "flash"
                             else "MessageYesNo")
                else:
                    _kind = {"ok": "MessageOK",
                             "yesno": "MessageYesNo"}.get(
                        str(step.params.get("style") or ""),
                        "MessageGoStop")
                _text = str(step.params.get("message")
                            or f"Confirm: {step.name}")
                _tmo = float(step.params.get("message_timeout_s") or 0.0)

                def _ask(_s, _k=_kind, _t=_text, _m=_tmo, _x=_external):
                    answer = env._fct_message_dialog(
                        _k, _t, timeout_s=_m)
                    if not _x and _k == "MessageOK":
                        return answer == "ok"
                    if _x and answer not in ("go", "yes"):
                        _stop_flag["stop"] = True
                        env._log(f"FCT {_t}: operator "
                                 f"{answer.upper()} -> FAIL (run stops)")
                        return False
                    if answer == "stop":
                        _stop_flag["stop"] = True
                        env._log(f"FCT {_t}: operator STOP -> FAIL "
                                 f"(run stops)")
                        return False
                    if answer == "go" or answer == "yes":
                        return True
                    if answer == "timeout" and _k == "MessageGoStop":
                        # M83/C8: a GoStop timeout FAILs and STOPS the run
                        _stop_flag["stop"] = True
                        env._log(f"FCT {_t}: operator timeout -> FAIL "
                                 f"(run stops)")
                        return False
                    # Yes: PASS (run continues); No / timeout: FAIL
                    # (M83/C8: No is FAIL now, the run CONTINUES)
                    return answer == "yes"
            else:                            # run_demo: simulated GO
                def _ask(s):
                    env._log("human answer GO (simulated)")
                    return True
            ctx.human_confirm = _ask
        elif step.params.get("fat_confirm"):
            # M238: a FAT row whose verdict needs the ears of a human
            # (fat.py MQS 1000 Hz tone).  The suite itself runs with the
            # script prompt disabled; this row pops the operator dialog.
            _fc = str(step.params.get("confirm_message") or step.name)
            if interactive:
                def _ask(s, _t=_fc):
                    answer = env._fct_message_dialog("MessageYesNo", _t)
                    if answer == "no":
                        _stop_flag["stop"] = True
                        env._log(f"FCT {_t}: operator NO -> FAIL "
                                 "(run stops)")
                        return False
                    return answer == "yes"
            else:
                def _ask(s):
                    env._log("human answer YES (simulated)")
                    return True
            ctx.human_confirm = _ask
        elif (step.category in (CATEGORY_CONSOLE, CATEGORY_TRANSFER)
              and not step.channel):
            if interactive:
                def _ask(s):
                    return env._fct_message_dialog(
                        "MessageOK", s.name) == "ok"
            else:
                def _ask(s):
                    env._log("human answer OK (simulated)")
                    return True
            ctx.human_confirm = _ask
        elif (step.category in (CATEGORY_CONSOLE, CATEGORY_TRANSFER)
                and step.channel
                and step.params.get("fct_console")
                and step.params.get("confirm_enabled")):
            # LEGACY marker: implicit popups are gone (unified model
            # 2026-10-28).  Such a row is normalized into an explicit
            # dialog step when the case list is loaded; if a stale
            # marker still arrives the step runs WITHOUT a popup.
            env._log("legacy implicit confirm ignored - use an explicit "
                     "dialog step")
        outcome = execute_fct_step(step, ctx)
        status = {VERDICT_PASS: StepStatus.PASS,
                  VERDICT_DONE: StepStatus.DONE,
                  VERDICT_FAIL: StepStatus.FAIL,
                  VERDICT_ERROR: StepStatus.ERROR,
                  VERDICT_WARN: StepStatus.WARN,
                  VERDICT_SKIP: StepStatus.IGNORED}.get(
            outcome.verdict, StepStatus.ERROR)
        self._put("fct", r, status, None, time.monotonic() - t0)
        if outcome.sub_items:
            # M107b: display-only fat.py per-item rows under the step row
            render = getattr(env, "_render_fct_sub_items", None)
            if callable(render):
                render(r, outcome.sub_items)
        if _stop_flag["stop"]:
            # GoStop STOP: the step FAILED and the run stops
            # (operator-style abort - flagged teardown rows still run)
            self.abort(trigger="operator")

    # ------------------------------------------------ FCT console (virtual)
    def _pick_serial_channel(self):
        """First connected serial console channel (the simulated DUT
        lives there); None when no serial channel is online."""
        mc = self.env.multi_console
        for key, ch in mc.channels.items():
            if ch["kind"] == "serial" and mc.channel_connected(key):
                return key
        return None

    def _exec_fct_console(self, r: int, kind: str, name: str,
                          t0: float) -> None:
        """Execute one FCT console-method step against the simulated
        DUT (Virtual mode).  The step parameters are embedded in the
        name: SendtoConsole / SendtoCLI send the first quoted segment
        as a command line, WaitforConsole / WaitforCLI poll the channel
        read buffer for the quoted keyword(s) (any match -> PASS), and
        CapturefromConsole / CapturefromCLI search the whole buffer at
        once.  Random Virtual faults arm the DUT: equipment error ->
        no reply (timeout with no bytes -> Error), test fail -> a reply
        without the expected keyword (-> FAIL)."""
        env = self.env
        quotes, rest = parse_console_step(name)
        # WIFI / Bluetooth rows exercise the same simulated CLI path
        # with the standard RF test commands and Pass/Success markers
        if kind == "WIFI" and not quotes:
            kind = "SendtoCLI"
            name = 'SendtoCLI: "wifi_test --scan"'
            quotes = ["wifi_test --scan", "Pass", "Success"]
        elif kind == "Bluetooth" and not quotes:
            kind = "SendtoCLI"
            name = 'SendtoCLI: "bt_test --scan"'
            quotes = ["bt_test --scan", "Pass", "Success"]
        mc = env.multi_console
        key = self._pick_serial_channel()

        def finish(verdict: str, log: str) -> None:
            self._put("fct", r, verdict, None, time.monotonic() - t0)
            env._log(log)

        if key is None:
            finish("Error", f"FCT {name}: no connected serial console "
                            f"channel -> Error")
            return
        worker = mc.channels[key]["worker"]
        timeout_ms = (env.fct_timeouts[r]
                      if r < len(env.fct_timeouts) else 5000)

        if kind == "SendtoConsole":
            # send only: the step passes when the payload was written
            # (FCT is always real - no virtual fault roll)
            payload = (quotes[0] if quotes
                       else console_keyword_fallback(rest))
            payload = payload.strip().strip("'\"").strip()
            if payload:
                mc.write_to_channel(key,
                                    (payload + "\r\n").encode("utf-8"))
            finish("PASS", f"FCT {name}: sent '{payload}' to the "
                           f"simulated DUT -> PASS")
            return

        if kind == "SendtoCLI":
            payload = (quotes[0] if quotes
                       else rest.split(",")[0].strip())
            payload = payload.strip().strip("'\"").strip()
            keywords = [q for q in quotes[1:] if q]
            # M78-4: the match window starts at the RUN start, not at
            # this command - text printed earlier in this same run on
            # this channel is still valid evidence.
            from_len = self.run_start_offsets.get(key, 0)
            if payload:
                mc.write_to_channel(key,
                                    (payload + "\r\n").encode("utf-8"))
            env._log(f"FCT {name}: sent '{payload}', waiting for "
                     f"{' / '.join(keywords) or 'a reply'} ...")
            self._fct_console_wait = {
                "row": r, "key": key, "name": name,
                "keywords": keywords, "from_len": from_len,
                "t0": t0,
                "budget_s": timeout_ms / 1000.0,
                "deadline": time.monotonic()
                + max(0.1, timeout_ms / 1000.0),
            }
            self._put("fct", r, StepStatus.RUNNING)
            return

        if kind in ("WaitforConsole", "WaitforCLI"):
            # M78-4: the match window is pinned at the RUN start (0
            # right after the Run-press clear), so text printed EARLIER
            # in this same run (e.g. the boot prompt during the Delay
            # row) still counts, while any previous-run text does not.
            keywords = [q for q in quotes if q]
            if not keywords:
                fallback = console_keyword_fallback(rest)
                keywords = [fallback] if fallback else []
            env._log(f"FCT {name}: waiting for "
                     f"{' / '.join(keywords) or 'output'} ...")
            env._log(f"FCT {name}: budget {timeout_ms / 1000.0:g}s "
                     f"(source timeout_ms)")
            self._fct_console_wait = {
                "row": r, "key": key, "name": name,
                "keywords": keywords,
                "from_len": self.run_start_offsets.get(key, 0),
                "t0": t0,
                "budget_s": timeout_ms / 1000.0,
                "deadline": time.monotonic()
                + max(0.1, timeout_ms / 1000.0),
            }
            self._put("fct", r, StepStatus.RUNNING)
            return

        # CapturefromConsole / CapturefromCLI: instant buffer capture
        # (FCT is always real - no virtual fault roll)
        keywords = [q for q in quotes if q]
        if not keywords:
            fallback = console_keyword_fallback(rest)
            keywords = [fallback] if fallback else []
        text = mc.get_read_buffer(key)[
            self.run_start_offsets.get(key, 0):].decode("utf-8", "replace")
        healthy = (not keywords) or any(k in text for k in keywords)
        if healthy:
            finish("PASS", f"FCT {name}: buffer contains "
                           f"{' / '.join(keywords)} -> PASS")
        else:
            expect = " / ".join(keywords) or "the expected output"
            finish("FAIL", f"FCT {name}: buffer does not contain "
                           f"{expect} -> FAIL")

    def _exec_fct_console_message(self, r: int, kind: str, name: str,
                                  t0: float) -> None:
        """Phase 1 of a Console-domain operator dialog (user direction
        2026-10-18): WAIT the expected message from the connected
        serial Console channel.  When it arrives the poll switches to
        Phase 2 (`_fct_console_message_answer`), which notifies the
        operator and judges the row.  The expected message comes from
        op_params (`expect_pass`) or from the quoted segment of the
        step name."""
        env = self.env
        op = (env.fct_op_params[r]
              if r < len(env.fct_op_params) else None) or {}
        cfg = op
        # M83/C8: the operator answer goes to the row's own channel.
        channel = str((op.get("fct_step") or {}).get("channel") or "")
        quotes, rest = parse_console_step(name)
        expected = str(cfg.get("expect_pass") or "").strip()
        if not expected:
            expected = quotes[0] if quotes \
                else console_keyword_fallback(rest)
        expected = expected.strip().strip("'\"").strip()
        keywords = [expected] if expected else []
        key = self._pick_serial_channel()
        if key is None:
            self._put("fct", r, StepStatus.ERROR, None,
                      time.monotonic() - t0)
            env._log(f"FCT {name}: no connected serial console "
                     f"channel -> Error")
            return
        wait_timeout = cfg.get("wait_timeout")
        if wait_timeout in (None, ""):
            wait_timeout = (env.fct_timeouts[r]
                            if r < len(env.fct_timeouts) else 10000) / 1000.0
        env._log(f"FCT {name}: waiting for console message "
                 f"{' / '.join(keywords) or 'output'} ...")
        env._log(f"FCT {name}: budget {float(wait_timeout):g}s "
                 f"(source timeout_ms)")
        # M78-4: the match window starts at the RUN start - the message
        # may legitimately have been printed earlier in this run.
        self._fct_console_wait = {
            "row": r, "key": key, "name": name,
            "keywords": keywords,
            "from_len": self.run_start_offsets.get(key, 0),
            "t0": t0,
            "budget_s": float(wait_timeout),
            "deadline": time.monotonic() + max(0.1, float(wait_timeout)),
            "message_kind": kind, "cfg": dict(cfg),
            "channel": channel,
        }
        self._put("fct", r, StepStatus.RUNNING)

    def _fct_console_message_answer(self, w: dict) -> None:
        """Phase 2 of a Console-domain operator dialog: the expected
        console message has arrived.  MessageOKtoConsole shows a
        non-blocking OK notice then sends ``send_ok``; the YesNo / GoStop
        toConsole kinds pop the modal dialog and send the answer to the
        row's OWN channel (M83/C8)."""
        env = self.env
        kind, name = w["message_kind"], w["name"]
        cfg = w.get("cfg") or {}
        channel = str(w.get("channel") or "")
        self._fct_console_wait = None
        t0 = w["t0"]
        if kind == "MessageOKtoConsole":
            # non-blocking notice, no console command: the run does not
            # stop for the OK click
            self._fct_message_notice(name)
            verdict = self._fct_message_action("MessageOKtoConsole", name,
                                               "ok", cfg, channel=channel)
        else:
            answer = env._fct_message_dialog(
                kind, name,
                timeout_s=float(cfg.get("timeout")
                                or cfg.get("message_timeout_s") or 0.0))
            verdict = self._fct_message_action(kind, name, answer, cfg,
                                               channel=channel)
        self._put("fct", w["row"],
                  StepStatus.DONE if verdict == "DONE"
                  else StepStatus.PASS if verdict == "PASS"
                  else StepStatus.FAIL if verdict == "FAIL"
                  else StepStatus.ERROR,
                  None, time.monotonic() - t0)

    def _fct_message_notice(self, name: str) -> None:
        """Show the non-blocking OK notice for MessageOKtoConsole: the
        Console keeps streaming while the operator reads it (user
        direction 2026-10-18).  The page owns the Qt widget; a headless
        env just logs."""
        fn = getattr(self.env, "_fct_message_notice", None)
        if callable(fn):
            fn(name)
        else:
            self.env._log(f"FCT {name}: operator notice shown")

    def _poll_fct_console(self) -> None:
        """Poll the pending console step: finish as soon as one of the
        keywords shows up in the channel read buffer, or judge
        Error (no reply at all) / FAIL (reply without the keyword) on
        timeout."""
        w = self._fct_console_wait
        if self.state != "running":
            self._fct_console_wait = None
            return
        mc = self.env.multi_console
        if w["key"] not in mc.channels:
            self._finish_console_wait(
                "Error", f"FCT {w['name']}: console channel removed "
                         f"-> Error")
            return
        buf = mc.get_read_buffer(w["key"])
        now = time.monotonic()
        if "last_len" not in w:
            w["last_len"] = w.get("from_len", 0)
            w["last_at"] = w.get("t0", now)
        if len(buf) != w["last_len"]:
            w["last_len"] = len(buf)
            w["last_at"] = now
        text = buf[w["from_len"]:].decode("utf-8", "replace")
        if w["keywords"] and any(k in text for k in w["keywords"]):
            if w.get("message_kind"):
                # the expected console message arrived: run the
                # Console-domain operator dialog (Phase 2)
                self._fct_console_message_answer(w)
            else:
                self._finish_console_wait(
                    "PASS", f"FCT {w['name']}: found "
                            f"{' / '.join(w['keywords'])} -> PASS")
            return
        if now < w["deadline"]:
            # M78-3: the stall watchdog runs INSIDE the wait loop - a
            # silent DUT fails long before the full budget is spent.
            # WATCHDOG SCOPE: CAN fail a keyword wait on a console
            # channel; MUST NEVER fail an operator message row
            # (``message_kind`` is excluded here).
            stall_s = float(self._watchdog_s or 0.0)
            if (not w.get("message_kind") and stall_s > 0
                    and w["keywords"]
                    and now - w["last_at"] >= stall_s):
                budget = float(w.get("budget_s") or 0.0)
                self._finish_console_wait(
                    "FAIL",
                    f"FCT {w['name']}: watchdog: no output for "
                    f"{stall_s:.1f}s (budget {budget:g}s not reached)")
            return  # keep waiting
        if len(buf) - w["from_len"] == 0:
            self.env._instrument_error("DAQ")
            self._finish_console_wait(
                "Error", f"FCT {w['name']}: timeout, no reply from the "
                         f"DUT -> Error")
        else:
            expect = " / ".join(w["keywords"]) or "the expected output"
            self._finish_console_wait(
                "FAIL", f"FCT {w['name']}: timeout, reply without "
                        f"{expect} -> FAIL")

    def _finish_console_wait(self, verdict: str, log: str) -> None:
        """Finalize the pending console step (verdict + duration)."""
        w = self._fct_console_wait
        self._fct_console_wait = None
        if w is None:
            return
        self._put("fct", w["row"], verdict, None,
                  time.monotonic() - w["t0"])
        self.env._log(log)

    # -------------------------------------------------- console connect
    def _fct_connect_targets(self) -> list[str]:
        """Console channels that must be connected before the FCT stage:
        the channels defined by the loaded project YAML (fallback: every
        channel with an endpoint configured) that are still offline."""
        mc = self.env.multi_console
        keys = mc.yaml_channel_keys()
        if keys is None:
            keys = [k for k in mc.channels if mc.channel_endpoint(k)]
        return [k for k in keys if not mc.channel_connected(k)]

    def _run_fct_connect_step(self) -> None:
        """("fctconn",) step: make sure every console channel from the
        project YAML is connected before FCT starts. Channels the user
        connected manually beforehand are skipped, missing ones are
        opened now. Channels that cannot be connected stop the run with
        an error popup and Overall Result FAIL (first FCT row -> Error)."""
        targets = self._fct_connect_targets()
        if not targets:
            self._run_index += 1
            self._wait_done = False
            return  # run timer continues with the FCT stage
        self._wait_done = True
        self._run_timer.stop()
        self.env._set_phase("Connecting console...")
        self.env._log("Connecting console channel(s) before FCT: "
                      + ", ".join(targets))
        self._fctconn_failed = []
        self._fctconn_pending = []
        mc = self.env.multi_console
        for key in targets:
            if mc.virtual_mode or mc.channel_endpoint(key):
                mc.open_channel(key)  # asynchronous worker thread
                self._fctconn_pending.append(key)
            else:
                # Real mode, endpoint not configured -> cannot connect
                self._fctconn_failed.append(key)
        self._fctconn_deadline = time.monotonic() \
            + self.fct_connect_timeout
        self._poll_fct_connect()

    def _poll_fct_connect(self) -> None:
        """Poll the connecting channels every 300 ms until all of them
        are up, their connect attempt has ended without a connection
        (worker thread finished) or the timeout elapses (Stop pressed
        -> just leave)."""
        if self.state != "running":
            return
        mc = self.env.multi_console
        still = []
        for key in self._fctconn_pending:
            if mc.channel_connected(key):
                continue  # endpoint open
            worker = mc.channels[key]["worker"]
            if (worker is None
                    or (hasattr(worker, "_running")
                        and not worker.isRunning())):
                # connect attempt ended without a connection
                self._fctconn_failed.append(key)
            else:
                still.append(key)  # worker alive, still connecting
        self._fctconn_pending = still
        if (self._fctconn_pending
                and time.monotonic() < self._fctconn_deadline):
            QTimer.singleShot(300, self, qt_safe(self._poll_fct_connect))
            return
        self._fctconn_failed.extend(self._fctconn_pending)
        self._fctconn_pending = []
        self._finish_fct_connect()

    def _finish_fct_connect(self) -> None:
        """Connect phase over: resume the run, or abort it with an error
        popup when any channel could not be connected."""
        if self._fctconn_failed:
            labels = ", ".join(
                self.env.multi_console.channels[k]["label"]
                for k in self._fctconn_failed)
            # the first FCT row reports the Error (legacy behavior)
            error_rows = ([("fct", 0)]
                          if self.env._fct_row_count() > 0 else [])
            self._abort_run(
                f"Stop: console channel(s) {labels} could not be "
                f"connected before FCT. Overall Result: FAIL",
                error_rows=error_rows)
            self.env._connect_failed_popup(labels)
            return
        self.env._log("Console channel(s) connected.")
        self.env._set_phase("Processing...")
        self._run_index += 1
        self._wait_done = False
        # polling stopped the run timer -> resume stepping from the
        # next step (the timer drives the per-step wait handling)
        self._run_timer.start()

    # ------------------------------------------------------- stop policy
    def _policy_abort_reason(self, kind: str, args: tuple) -> str | None:
        """Check the just-finished step against the Overall Flow stop
        strategies (mtkgui.engine.policies). Returns an abort log
        message, or None to continue."""
        if kind == "ict":
            r = args[0]
            result = self._results.get(("ict", r))
            name = self.env.ict_steps[r][1]
            stop_fail, stop_short = self.env._stop_flags()
            return policy_abort_reason(
                "ict", result, name,
                is_short=is_impedance_short(self.env.ict_steps[r]),
                stop_if_failure=stop_fail,
                stop_if_any_short=stop_short)
        if kind == "fct":
            r = args[0]
            result = self._results.get(("fct", r))
            name = (self.env.fct_rows[r]
                    if r < len(self.env.fct_rows) else "")
            stop_fail, _stop_short = self.env._stop_flags()
            # M115: the published step marker carries the per-step policy
            marker = (self.env.fct_op_params[r] or {}).get("fct_step") \
                if r < len(self.env.fct_op_params) else None
            # M201: the per-row Stop on fail flag (default False).
            # The retired on_fail string is never read: an old marker
            # must open with the new default (continue), not silently
            # keep the old builder's abort.
            stop_on_fail = bool(marker.get("stop_on_fail", False)) \
                if isinstance(marker, dict) else False
            on_fail = "abort" if stop_on_fail else "continue"
            return policy_abort_reason(
                "fct", result, name, stop_if_failure=stop_fail,
                on_fail=on_fail)
        return None

    # -------------------------------------------------------- run control
    def _complete_stage(self, r: int) -> None:
        """Close one Overall Flow stage: roll up its child verdicts and
        record the duration (s).  Never PASS when a child failed."""
        duration = time.monotonic() - self._stage_start
        kind = "ict" if r == 0 else "fct"
        verdict = stage_verdict(self._results, kind)
        if verdict == "Pending" and getattr(self.env, "virtual_mode", False):
            # 2026-12-14: a Virtual ICT reading without limits is a PASS -
            # the virtual canvas knows only PASS / FAIL / Ignore, so a
            # simulated stage may not close as FAIL for a yellow row
            verdict = "PASS"
        status = (StepStatus.PASS if verdict in ("PASS", None)
                  else StepStatus.FAIL)
        self._put("stage", r, status, None, duration)
        self._stage_start = time.monotonic()

    def start(self, lr_total: int = 1) -> None:
        """Start the run state machine (the page performs the run
        gates, button state and product input locking first).

        Terminal states (aborted / frozen) are rolled back to idle
        automatically first — the composite transition is legal and
        traced.  Starting from 'paused' or 'running' is illegal and
        raises: resume() / abort() decide those states' fate."""
        if self.state == "paused":
            raise RuntimeError(
                "cannot start from 'paused': resume() or abort() first")
        if self.state == "running":
            raise RuntimeError("cannot start: a run is already active")
        if self.state in ("aborted", "frozen"):
            self._transition("idle", "reset")
        self._fct_vars_cache = None
        self._transition("running", "operator")
        self._interrupted = False
        self._lr_total = max(1, int(lr_total))
        self._lr_done = 0
        if self.retry_count:
            self.env._log(
                f"Step retry enabled: {self.retry_count} attempt(s) on "
                f"FAIL/ERROR (source: {self.retry_source})")
        self._begin_cycle()

    def _begin_cycle(self) -> None:
        env = self.env
        self.reset_results()
        # v2-9b: every run starts with the rails capture disarmed
        self._rails_armed = False
        # M78-3: ONE application-level watchdog (Tools > FCT Watchdog).
        # Re-read at every run start; 0 disables it.  NOT a YAML field.
        # WATCHDOG SCOPE: CAN fail console / SSH / host-output steps that
        # wait for positive evidence; MUST NEVER fail operator dialogs,
        # expected-absence rows, or Delay / op steps.
        try:
            self._watchdog_s = max(0.0, float(
                getattr(env, "fct_watchdog_s", 8.0) or 0.0))
        except (TypeError, ValueError):
            self._watchdog_s = 8.0
        # M78-4: pressing Run starts a CLEAN DUT log.  The read buffers
        # of every channel the sequence will use are cleared and pinned
        # to offset 0 BEFORE step 1; a previous run's text can never
        # satisfy the new run's expectations.
        mc = getattr(env, "multi_console", None)
        discarded = 0
        self.run_start_offsets = {}
        self.run_pulled_files.clear()
        self.fat_cache.clear()
        self.firmware_flash_logs.clear()
        if mc is not None:
            for key in list(getattr(mc, "channels", {})):
                try:
                    discarded += len(mc.get_read_buffer(key))
                except Exception:            # noqa: BLE001 - headless
                    pass
                mc.clear_read_buffer(key)
                self.run_start_offsets[key] = 0
        self.run_id = str(
            getattr(env, "run_id", "") or time.strftime("%Y%m%d_%H%M%S"))
        missing = getattr(env, "previous_artifacts_missing", None)
        try:
            previous_missing = bool(missing()) if callable(missing) else False
        except Exception:                    # noqa: BLE001 - never block
            previous_missing = False
        if previous_missing:
            # a warning only - the run must never be refused
            env._log(
                f"WARNING: previous run artifacts not found; discarding "
                f"{discarded} bytes of console evidence")
        env._log(f"run {self.run_id} start: console cleared "
                 f"({discarded} bytes discarded)")
        env._log(f"watchdog {self._watchdog_s:.1f}s "
                 f"(Tools > FCT Watchdog)")
        # the page clears the Console display on this signal (still
        # before step 1; aborts inside step 1 keep the buffer cleared)
        self.cycle_reset.emit()
        env._set_phase("Init...")
        self._interrupted = False
        self._wait_done = False
        self._fct_console_wait = None
        self._run_start = time.monotonic()
        self._stage_start = self._run_start
        # stages disabled in Overall Flow are skipped, Status -> Skip
        for r, on in enumerate(env.overall_en()):
            if not on:
                self.stage_skipped.emit(
                    r, f"Overall Flow {env._stage_name(r)} "
                       f"-> Skip (disabled)")
        self._run_steps = env._steps_template(
            len(env.ict_steps), env._fct_row_count())
        self._run_index = 0
        if self._lr_total > 1:
            env._log(f"Long Run cycle {self._lr_done + 1}/"
                     f"{self._lr_total} started.")
        else:
            env._log("Run started.")
        self._run_timer.start()

    def _start_next_cycle(self) -> None:
        """Long Run pause elapsed -> auto-increment SN and start again."""
        if self.state != "running":
            return  # stopped during the interval
        self.env._next_serial()
        self._begin_cycle()

    def _run_step(self) -> None:
        if self._fct_dialog_open:
            return  # operator message dialog open: timer ticks paused
        # operator pause takes effect at this step boundary: the run
        # index IS the checkpoint (finished steps stay finished, their
        # results stay collected); resume() continues from here
        if self._pause_requested:
            self._pause_requested = False
            self._transition("paused", "operator")
            return
        try:
            self._run_step_body()
        except Exception as exc:
            # P1 Task5: fine-grained failure branches replace the old
            # blanket freeze (the state machine / retry core is
            # untouched; this is the safety-net handler only)
            self._handle_failure_event(classify_exception(exc,
                                                          source="runner"))

    def _run_step_body(self) -> None:
        if self._fct_console_wait is not None:
            # a console FCT step is waiting for the DUT reply: poll the
            # channel read buffer instead of advancing to the next step
            self._poll_fct_console()
            return
        env = self.env
        if self._run_index >= len(self._run_steps):
            self._finish_run()
            return
        env._emit_progress(self._run_index, len(self._run_steps))
        kind, *args = self._run_steps[self._run_index]
        # disabled ICT / FCT steps are marked Ignore
        if kind == "ict" and not env.ict_enables[args[0]]:
            self._put("ict", args[0], StepStatus.IGNORED)
            env._log(f"ICT {env.ict_steps[args[0]][1]} "
                     f"-> IGNORE (disabled)")
            self._run_index += 1
            self._wait_done = False
            return
        if kind == "fct" and not env.fct_enables[args[0]]:
            self._put("fct", args[0], StepStatus.IGNORED)
            env._log(f"FCT {env.fct_rows[args[0]]} -> IGNORE (disabled)")
            self._run_index += 1
            self._wait_done = False
            return
        # console channels must be connected before the FCT stage starts
        if kind == "fctconn":
            self._run_fct_connect_step()
            return
        # per-step wait time (ms): pause before executing
        if kind in ("ict", "fct", "stage"):
            if kind == "ict":
                wait = env.ict_waits[args[0]]
            elif kind == "fct":
                wait = env.fct_waits[args[0]]
            else:
                wait = 0
            if wait > 0 and not self._wait_done:
                self._wait_done = True
                env._log(f"Wait {wait} ms ...")
                self._run_timer.stop()
                QTimer.singleShot(wait, self, qt_safe(self._resume_step))
                return
        self._wait_done = False
        self._timeout_retried = False   # one reset+retry per step
        step_index = self._run_index
        self._run_index += 1
        env._set_phase("Processing...")
        self.step_started.emit(step_index)
        self._step_t0 = time.monotonic()
        if kind == "ict":
            self._exec_with_retry("ict", args)
        elif kind == "fct":
            self._exec_with_retry("fct", args)
        elif kind == "stage":
            self._complete_stage(args[0])
        env._update_result()
        self.step_finished.emit(step_index, self._step_result(kind, args))
        # Overall Flow stop strategies (stop if failure / any short)
        # -- evaluated AFTER the retry attempts are exhausted
        reason = self._policy_abort_reason(kind, args)
        if reason:
            self._abort_run(reason)

    def _resume_step(self) -> None:
        """Per-step wait elapsed -> continue the sequence."""
        if self.state != "running":
            return  # paused or stopped during the wait
        self._run_step()
        if self.state == "running":
            self._run_timer.start()

    def _handle_failure_event(self, event) -> None:
        """Differentiated handling of one classified failure.

        Priority: an operator abort intercepts every automatic branch.
        TIMEOUT gets one reset+retry per step; RESOURCE terminates the
        run; everything else freezes the engine (alarm + keep data)."""
        if self._interrupted or self.state not in ("running", "paused"):
            return  # operator stop wins; nothing to do when stopped
        if event.kind is FailureKind.TIMEOUT and not self._timeout_retried:
            # timeout-specific reset strategy: clear the wait state and
            # re-dispatch the same step exactly once
            self._timeout_retried = True
            self._wait_done = False
            self.env._log(failure_log_line(event, "reset+retry-once"))
            try:
                self._run_step_body()
                return
            except Exception as exc2:
                # the retry failed too: fall through to the generic
                # handling with the retry's own classification
                event = classify_exception(exc2, source="runner")
                self.env._log(failure_log_line(event, "retry failed"))
        action = ("abort" if event.kind is FailureKind.RESOURCE
                  else "freeze")
        self.env._log(failure_log_line(event, action))
        if event.kind is FailureKind.RESOURCE:
            self.abort(trigger="system")   # terminate: no auto retry
        else:
            self.freeze(f"{event.kind.value}: {event.message}")

    def _finish_run(self) -> None:
        """One cycle completed without interruption -> judge result;
        Long Run may start the next cycle after the pause."""
        self._run_timer.stop()
        total = len(self._run_steps)
        cycle_s = time.monotonic() - self._run_start
        self._lr_done += 1
        if self._lr_done < self._lr_total:
            wait = self.env._interval_s()
            self.env._log(f"Long Run cycle {self._lr_done}/"
                          f"{self._lr_total} finished; next cycle in "
                          f"{wait:g} s")
            self.env._set_phase(f"Waiting {wait:g} s ...")
            self.run_finished.emit(
                {"reason": "cycle", "progress": True, "total": total,
                 "cycle_s": cycle_s, "reset_phase": False,
                 "remaining": [], "counted": True})
            self._lr_wait_timer.start(int(wait * 1000))
            return  # still "running": Run disabled, Stop enabled
        # all cycles done
        self._transition("idle", "auto")
        if self.verdict() == "FAIL":
            self.env._log("Run finished with failures (stop policy off) "
                          "-> Overall Result: FAIL")
        else:
            self.env._log("Overall flow: ICT -> FCT all PASS")
        if self._lr_total > 1:
            self.env._log(f"Long Run complete: {self._lr_total} cycles.")
        self.run_finished.emit(
            {"reason": "complete", "progress": True, "total": total,
             "cycle_s": cycle_s, "reset_phase": True,
             "remaining": [], "counted": True})

    def _abort_run(self, reason: str, *, counted: bool = True,
                   reset_phase: bool = True,
                   error_rows: list | None = None) -> None:
        """Stop-policy abort: a FAIL/short triggered an Overall Flow
        policy (or the console connect failed). Remaining items are
        blanked and the product is counted FAIL — unlike the operator
        Stop button, which yields IGNORE.  error_rows are rendered as
        Error instead of being blanked (e.g. the first FCT row after a
        console connect failure).

        TEARDOWN GUARANTEE: rows tagged params.teardown=True (e.g.
        DUT shutdown, host iperf3 server stop) run SYNCHRONOUSLY even on
        abort — cleanup must never be skipped."""
        self._run_timer.stop()
        self._lr_wait_timer.stop()
        self._fct_console_wait = None
        error_set = {tuple(x) for x in (error_rows or [])}
        for kind, row in error_rows or []:
            self._put(kind, row, StepStatus.ERROR)
        remaining = [
            s for s in self._run_steps[self._run_index:]
            if (s[0], s[1] if len(s) > 1 else -1) not in error_set]
        # run teardown rows synchronously BEFORE transitioning to idle
        executed = self._run_teardown_sync(remaining)
        if executed:
            done_set = {tuple(x) for x in executed}
            remaining = [s for s in remaining
                         if (s[0], s[1] if len(s) > 1 else -1)
                         not in done_set]
        self._transition("idle", "auto")
        self._interrupted = False
        if reset_phase:
            self.env._clear_highlight()
        self.env._log(reason)
        self.run_finished.emit(
            {"reason": "complete", "progress": False,
             "total": len(self._run_steps),
             "cycle_s": time.monotonic() - self._run_start,
             "reset_phase": reset_phase, "remaining": remaining,
             "counted": counted})

    def abort(self, trigger: str = "operator") -> None:
        """Stop / terminate the run from 'running' or 'paused'
        (trigger 'operator' for the Stop button, 'system' when a
        resource-classified failure terminates the run).  Remaining
        test items are left blank; the Overall Result is FAIL when any
        executed item failed, otherwise IGNORE (stop with no FAIL
        item);
        the engine parks in the 'aborted' terminal state (start()
        auto-resets it, or reset_state() rolls back)."""
        if self.state not in ("running", "paused"):
            return
        self._run_timer.stop()
        self._lr_wait_timer.stop()
        self._fct_console_wait = None
        self._pause_requested = False
        self._interrupted = True
        # TEARDOWN GUARANTEE: run params.teardown=True FCT rows
        # synchronously before parking in 'aborted' — cleanup (DUT
        # shutdown, host iperf3 stop) must never be skipped on the
        # operator/system abort paths either.
        remaining = list(self._run_steps[self._run_index:])
        executed = self._run_teardown_sync(remaining)
        if executed:
            done_set = {tuple(x) for x in executed}
            remaining = [s for s in remaining
                         if (s[0], s[1] if len(s) > 1 else -1)
                         not in done_set]
        self._transition("aborted", trigger)
        who = "operator" if trigger == "operator" else trigger
        # verdict must be taken BEFORE the transition would change it;
        # teardown rows may have written PASS/FAIL into the table just
        # above, so read the current table state here.
        result = "FAIL" if self.verdict() == "FAIL" else "IGNORE"
        self.env._log(f"Run terminated ({who}) -> "
                      f"Overall Result: {result}")
        self.run_finished.emit(
            {"reason": "stop", "progress": False, "total": 0,
             "cycle_s": 0.0, "reset_phase": True,
             "remaining": remaining,
             "counted": False})

    # ------------------------------------------------- teardown guarantee
    def _run_teardown_sync(self, remaining: list) -> list:
        """Execute params.teardown=True FCT rows SYNCHRONOUSLY.

        Called from _abort_run (stop_if_failure tripped) and abort()
        (operator Stop / system RESOURCE failure) so that cleanup rows
        - DUT 'shutdown now', host iperf3 server stop, - still run even
        though the rest of the sequence was aborted.  The rows are
        taken from ``remaining`` (the run-steps that have NOT been
        executed yet); non-teardown rows are left blank.

        Each teardown row is logged as a regular FAIL/PASS result in
        the fct_rows list so the report reflects the cleanup status.
        Returns the (kind, row) tuples of the rows that were executed
        so the caller can EXCLUDE them from the emitted ``remaining``
        (the page blanks every remaining row - already-judged teardown
        results must not be wiped)."""
        from ..gui.yamlbuild.fct_build import FctStep
        from .fct_exec import (
            FctContext, execute_fct_step,
            VERDICT_PASS, VERDICT_DONE, VERDICT_FAIL, VERDICT_ERROR,
        )
        env = self.env
        teardown_indices: list[int] = []
        for kind, *args in remaining:
            if kind != "fct":
                continue
            r = args[0]
            if r >= len(env.fct_op_params):
                continue
            marker = (env.fct_op_params[r] or {}).get("fct_step")
            if not marker:
                continue
            step = FctStep.from_dict(marker)
            if not step.params.get("teardown"):
                continue
            teardown_indices.append(r)
        if not teardown_indices:
            return []
        # ---- build a FctContext (same shape as _exec_fct_b3) ----
        try:
            from ..gui import identity
            station, user = (identity.get_station_id(),
                             identity.get_user())
        except Exception:                    # noqa: BLE001
            station, user = "", ""
        ctx = FctContext(station_id=station, user=user,
                         log_sink=env._log,
                         keyword_pass=list(getattr(
                             env, "fct_keyword_pass", ()) or ()),
                         keyword_fail=list(getattr(
                             env, "fct_keyword_fail", ()) or ()),
                         dut_report=str(getattr(env, "run_dir", None)
                                        or dut_folder()),
                         plan_dir=_env_plan_dir(env),
                         pulled_files=self.run_pulled_files,
                         watchdog_s=self._watchdog_s,
                         firmware=dict(getattr(env, "firmware_config",
                                              None) or {}),
                         flash_logs=self.firmware_flash_logs,
                         # Teardown is synchronous cleanup after an abort;
                         # it never owns an interactive flash verdict.
                         flash_verdict=None,
                         rf_demo=bool(getattr(env, "rf_demo", False)),
                         run_vars=self._fct_run_vars(env))
        ctx.fat_cache = self.fat_cache
        # bind console channel (if any teardown needs it)
        needs_console = any(
            FctStep.from_dict(
                (env.fct_op_params[r] or {}).get("fct_step") or {}
            ).channel
            for r in teardown_indices)
        if needs_console:
            from .fct_channels import ConsoleBufferChannel
            mc = getattr(env, "multi_console", None)
            if mc is not None:
                try:
                    from PySide6.QtWidgets import QApplication
                    pump = QApplication.processEvents
                except Exception:
                    pump = None
                for key, ch in mc.channels.items():
                    if ch.get("kind") == "serial":
                        offset = self.run_start_offsets.get(key)
                        if offset is None:
                            offset = len(mc.get_read_buffer(key))
                            self.run_start_offsets[key] = offset
                        ctx.channels[key] = ConsoleBufferChannel(
                            mc, key, pump=pump, start_offset=offset)
        # ---- execute each teardown row ----
        for r in teardown_indices:
            marker = (env.fct_op_params[r] or {}).get("fct_step") or {}
            step = FctStep.from_dict(marker)
            try:
                outcome = execute_fct_step(step, ctx)
                if outcome.verdict == VERDICT_PASS:
                    self._put("fct", r, StepStatus.PASS, outcome.reason)
                elif outcome.verdict == VERDICT_DONE:
                    self._put("fct", r, StepStatus.DONE, outcome.reason)
                elif outcome.verdict == VERDICT_ERROR:
                    self._put("fct", r, StepStatus.ERROR, outcome.reason)
                elif outcome.verdict == VERDICT_WARN:
                    self._put("fct", r, StepStatus.WARN, outcome.reason)
                else:
                    self._put("fct", r, StepStatus.FAIL, outcome.reason)
                if outcome.sub_items:
                    render = getattr(env, "_render_fct_sub_items", None)
                    if callable(render):
                        render(r, outcome.sub_items)
            except Exception as exc:        # noqa: BLE001 - never let
                self._put("fct", r, StepStatus.ERROR,
                          f"teardown exception: {exc}")
        return [("fct", r) for r in teardown_indices]

    def run_demo(self) -> None:
        """Synchronous full pass (used by smoke test); honors the
        Overall Flow EN checkboxes.  The operator answer is simulated
        (PASS) and no message dialogs pop up."""
        env = self.env
        t0 = time.monotonic()
        self.reset_results()
        self._stage_start = t0
        en = env.overall_en()
        if en[0]:
            for r in range(len(env.ict_steps)):
                if env.ict_enables[r]:
                    self.step_started.emit(r)
                    self._step_t0 = time.monotonic()
                    self._exec_with_retry("ict", (r,), interactive=False)
                    self.step_finished.emit(r,
                                            self._step_result("ict", (r,)))
                else:
                    env._fill_ict_row(r, placeholder=False)
                    self._put("ict", r, StepStatus.IGNORED)
                    env._log(f"ICT {env.ict_steps[r][1]} "
                             f"-> IGNORE (disabled)")
            self._complete_stage(0)
        else:
            self.stage_skipped.emit(0, "Overall flow: ICT -> Skip "
                                       "(disabled)")
        if en[1]:
            for r in range(env._fct_row_count()):
                if env.fct_enables[r]:
                    self.step_started.emit(r)
                    self._step_t0 = time.monotonic()
                    self._exec_with_retry("fct", (r,), interactive=False)
                    self.step_finished.emit(r,
                                            self._step_result("fct", (r,)))
                else:
                    self._put("fct", r, StepStatus.IGNORED)
                    env._log(f"FCT {env.fct_rows[r]} "
                             f"-> IGNORE (disabled)")
            self._complete_stage(1)
        else:
            self.stage_skipped.emit(1, "Overall flow: FCT -> Skip "
                                       "(disabled)")
        env._log("Overall flow: ICT -> FCT all PASS")
        self.run_finished.emit(
            {"reason": "complete", "progress": False, "total": 0,
             "cycle_s": time.monotonic() - t0, "reset_phase": False,
             "remaining": [], "counted": True})
