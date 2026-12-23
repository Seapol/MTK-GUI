# -*- coding: utf-8 -*-
"""FCT step executors + message judgement engine (B4 design §1-§5).

One executor, four flows (MESSAGE_CHECK / GUI_CONFIRM / CLI_RUN /
EXTERNAL_TOOL), a shared retry loop and the negative-wins keyword
judge.  Pure engine: the Qt dialog is injected as a HOOK
(`context.human_confirm`), so everything is headless-testable and the
GUI plugs it in later (Virtual mode auto-answers in tests).

RED LINE honoured from B3: the JUDGEMENT implemented here is the
signed-off B4 scope (keyword tables + exit-code joint judgement +
human answer) — no instrument/ICT logic.
"""
from __future__ import annotations

import copy
import os
import re
import threading
import time
from dataclasses import dataclass, field

from .fct_channels import SubprocessFctChannel, VirtualFctChannel
from .fct_channels import ChannelClosed
from .fct_vars import render_variables
from ..startup_timing import begin as _span_begin, end as _span_end
from ..gui.yamlbuild.fct_build import FctStep
from .step_types import (
    CATEGORY_CONSOLE,
    CATEGORY_EXTERNAL_GUI,
    CATEGORY_MESSAGE,
    CATEGORY_OPERATION,
    CATEGORY_TRANSFER,
    CATEGORY_WIFI,
    CATEGORY_BLUETOOTH,
)

#: internal executor routes (M160): derived from category + type, so the
#: concrete execution logic below stays exactly as it was.
_ROUTE_MESSAGE_CHECK = "message_check"
_ROUTE_GUI_CONFIRM = "gui_confirm"
_ROUTE_FLASH = "flash"
_ROUTE_EXTERNAL_TOOL = "external_tool"
_ROUTE_OPERATION = "operation"
_ROUTE_CLI_RUN = "cli_run"


def _route(step) -> str:
    """The legacy execution route of one step (category + type)."""
    category = str(getattr(step, "category", "") or "")
    sub_type = str(getattr(step, "type", "") or "")
    if category == CATEGORY_OPERATION:
        params = dict(getattr(step, "params", None) or {})
        # FCT Power On/Off on a bare-metal bench has no instrument
        # gateway: a step that carries a dialog ``style`` (gostop / ok /
        # yesno) and no concrete op name is an operator gate, never an
        # instrument op.
        if not params.get("op") and params.get("style") is not None:
            return _ROUTE_GUI_CONFIRM
        return (_ROUTE_EXTERNAL_TOOL if sub_type == "delay"
                else _ROUTE_OPERATION)
    if category == CATEGORY_EXTERNAL_GUI:
        return _ROUTE_FLASH if sub_type == "flash" else _ROUTE_GUI_CONFIRM
    if category == CATEGORY_MESSAGE:
        return _ROUTE_GUI_CONFIRM
    if category == CATEGORY_CONSOLE:
        if sub_type == "cli":
            # a CLI burn with a console channel runs over that console
            # (the historic CLI_RUN path); without one it is the host
            # CLI burn tool (uuu.exe ...)
            return _ROUTE_CLI_RUN if getattr(step, "channel", "") \
                else _ROUTE_EXTERNAL_TOOL
        return _ROUTE_MESSAGE_CHECK
    if category == CATEGORY_TRANSFER:
        return (_ROUTE_MESSAGE_CHECK if sub_type in ("sftp_put", "sftp_get")
                else _ROUTE_EXTERNAL_TOOL)
    if category in (CATEGORY_WIFI, CATEGORY_BLUETOOTH):
        return _ROUTE_EXTERNAL_TOOL
    return _ROUTE_MESSAGE_CHECK

VERDICT_PASS = "PASS"
VERDICT_DONE = "DONE"
VERDICT_FAIL = "FAIL"
VERDICT_ERROR = "ERROR"
VERDICT_SKIP = "SKIP"
#: M238: a third-party report (fat.py WARN) says "look at this, it is
#: not a defect".  Amber in the table, never counted as PASS or FAIL.
VERDICT_WARN = "WARN"

#: M78-3 stall watchdog: a step that produced NO new bytes for this
#: long while still waiting for its positive evidence fails EARLY.
#: ONE application-level value (Tools > FCT Watchdog); 0 disables it.
DEFAULT_STALL_S = 8.0

#: M78-2 scheduling tolerance: the polling loops can overshoot their
#: deadline by one read slice.  A genuine overrun is seconds late - a
#: step inside this grace window is still on time.
BUDGET_GRACE_S = 0.25

#: m118 §4: quiet window used to drop stale console bytes before a send.
FLUSH_QUIET_S = 0.2


def _over_budget(elapsed: float, budget_s: float) -> bool:
    return budget_s > 0 and elapsed > budget_s + max(
        BUDGET_GRACE_S, budget_s * 0.01)


def _step_budget(step) -> float:
    """The row's resolved wall-clock budget in seconds (0 = unlimited)."""
    try:
        return max(0.0, float(getattr(step, "timeout_s", 0.0) or 0.0))
    except (TypeError, ValueError):
        return 0.0


# m119 verdict ownership: a DUT measurement runner returns PASS / FAIL /
# ERROR with the m114 rule in mind - FAIL is a DUT functional defect,
# ERROR is the MTK platform / bench (no measurement, no console, no
# server).  "Command never reported anything" is an ERROR, never a FAIL.
_DUT_VERDICT_MAP = {
    "PASS": VERDICT_PASS,
    "FAIL": VERDICT_FAIL,
    "ERROR": VERDICT_ERROR,
}


def _dut_verdict(verdict: str) -> str:
    return _DUT_VERDICT_MAP.get(str(verdict).upper(), VERDICT_ERROR)


def _watchdog_s(ctx) -> float:
    """Effective app-level stall watchdog window (0 = disabled)."""
    try:
        return max(0.0, float(getattr(ctx, "watchdog_s",
                                     DEFAULT_STALL_S) or 0.0))
    except (TypeError, ValueError):
        return DEFAULT_STALL_S


def _watchdog_reason(stall_s: float, budget_s: float) -> str:
    return (f"watchdog: no output for {stall_s:.1f}s "
            f"(budget {budget_s:g}s not reached)")


def _activity_marker(channel):
    """Monotonic traffic counter for the stall watchdog (None when the
    channel cannot report it - the loop then falls back to the batch)."""
    fn = getattr(channel, "received_len", None)
    if not callable(fn):
        return None
    try:
        return int(fn())
    except Exception:                 # noqa: BLE001 - best effort
        return None


def _expects_positive(step) -> bool:
    """True when the step waits for a POSITIVE pattern (watchdog-eligible).
    An expected=no / clean-window row has no positive evidence to
    await, so the stall watchdog must never fail it.

    WATCHDOG SCOPE: it CAN fail console / SSH / host-output steps that
    wait for positive evidence; it MUST NEVER fail operator dialogs,
    expected-absence rows, or Delay / op steps."""
    p = step.params or {}
    if not bool(p.get("capture_is_expected", True)):
        return False
    if str(p.get("expect_pass_re") or ""):
        return True
    if str(p.get("capture_end_line") or ""):
        return True
    if not (p.get("expect_fail_re") or p.get("capture_end_line")):
        return bool(step.expect_pass)
    return False


def console_line(payload: str) -> str:
    """The ONE console line payload: ``text`` + a single ``\\n``.

    No leading byte and no ``\\r``: a Linux DUT tty in canonical mode
    maps CR to NL (ICRNL), so ``"y\\r\\n"`` is delivered as TWO line
    breaks - the answer line and an empty line that the DUT script's
    next ``input()`` consumes as an empty answer (M22h earphone bug).
    Every FCT console write must go through this helper."""
    return str(payload) + "\n"


@dataclass
class FctOutcome:
    """One step verdict (B4 §1.5)."""
    verdict: str
    reason: str = ""
    lines: list = field(default_factory=list)
    #: M107b: display-only per-item rows parsed from a fat.py Summary
    #: table.  Each entry is ``{"label": str, "status": str,
    #: "duration_s": float}``; the GUI renders them under the step row
    #: and they never become runner keys.
    sub_items: list = field(default_factory=list)


def judge_keywords(lines: list, pass_kw: list, fail_kw: list) -> tuple:
    """Negative-wins keyword judgement over captured lines.

    The WHOLE captured batch is scanned for negative keywords FIRST —
    a trailing error line flips the verdict even after a positive hit
    in the same batch (B4 §1.3 negative-wins rule).

    Returns:
        (verdict, reason) - ("PASS", "<kw>") / ("FAIL", "<kw>") /
        ("", "") when nothing matched.
    """
    pl = [k.lower() for k in pass_kw]
    fl = [k.lower() for k in fail_kw]
    for line in lines:
        low = line.lower()
        for kw in fl:
            if kw and kw in low:
                return VERDICT_FAIL, kw
    for line in lines:
        low = line.lower()
        for kw in pl:
            if kw and kw in low:
                return VERDICT_PASS, kw
    return "", ""


@dataclass
class FctContext:
    """Everything an executor needs besides the step (injected —
    headless-testable; the GUI binds the real sinks)."""
    channels: dict = field(default_factory=dict)   # key -> FctChannel
    station_id: str = ""
    user: str = ""
    log_sink: object = None        # callable(str) -> None (EventLog)
    human_confirm: object = None   # callable(FctStep) -> bool (GO=True)
    #: callable(op_name, params) -> "Done" | "Error" for standard
    #: operation rows (rack PSU Power On/Off, fixture clamp/lock driven
    #: by U2355A DIO). When None an op-flagged GUI_CONFIRM is an ERROR.
    run_op: object = None
    keyword_pass: list = field(default_factory=list)
    keyword_fail: list = field(default_factory=list)
    #: DUT Report folder (str) for the ``{{dut_report}}`` template
    #: token in sftp_get / sftp_put local paths. Empty = no replacement.
    dut_report: str = ""
    #: M200: read-only static variables copied from the Equipment / YAML
    #: snapshot at run start.  Console commands / transfer paths render
    #: ``{{name}}`` against this table.  Dynamic per-DUT values are not
    #: present until the preflight design is signed off.
    run_vars: dict = field(default_factory=dict)
    #: project folder name under the projects workspace (e.g.
    #: "FRDM-IMX93") - serial-push local files resolve relative to it.
    #: Empty = local paths must be absolute.
    project_base: str = ""
    #: folder holding the loaded project / release plan.  Relative deploy
    #: paths are resolved next to the plan first so a shipped example
    #: works without a projects/ tree (e.g. examples/fct_frdm_imx93).
    plan_dir: str = ""
    #: optional callable(title) -> context manager yielding a
    #: stage(value, label) callback (the GUI binds busy_progress); used
    #: to show a foreground bar for the long serial asset deploy. None
    #: in headless runs (the transfer proceeds without a dialog).
    progress_factory: object = None
    #: M238: run-scoped fat.py Summary table.  The FIRST FAT row runs
    #: the whole suite once and fills this; every later FAT row picks
    #: its own item out of it instead of re-running the script (a
    #: 24-row single-test sweep re-printed the 135-line setup block
    #: 24 times and took ~9 min).  Keys: ``rows`` (the parsed tuples)
    #: and ``items`` (normalised name -> item dict).
    fat_cache: dict = field(default_factory=dict)
    #: M80-F: DUT files this run pulled to the host (local paths, newest
    #: last).  The report prefers the newest ``fat.log`` among them.
    pulled_files: list = field(default_factory=list)
    #: M78-3: application-level stall watchdog window in seconds
    #: (Tools > FCT Watchdog). 0 disables it. NOT a YAML field.
    watchdog_s: float = DEFAULT_STALL_S
    #: v2-15 D: node 03 firmware config (``firmware.<slot>``) — the single
    #: source for a FLASH step's method + CLI/GUI fields.
    firmware: dict = field(default_factory=dict)
    #: node 03 item snapshots captured by the FCT run, in sequence order;
    #: the DUT report renders them as the Firmware Flash chapter.
    flash_logs: list = field(default_factory=list)
    #: optional callable(step, tool_path) -> "continue" | "relaunch" |
    #: anything else.  The GUI guard never closes the operator's process.
    gui_guard: object = None
    #: optional callable(step) -> bool.  Formal FCT GUI flashing asks the
    #: operator PASS / FAIL after the third-party tool finishes; Test mode
    #: leaves this None because it only proves the tool launches.
    flash_verdict: object = None

    #: M160: headless demo only — the RF ENVIRONMENT is simulated when
    #: no real access point exists.  The GUI runner never sets this.
    rf_demo: bool = False

    def log(self, message: str) -> None:
        line = f"[{self.station_id}] [{self.user}] {message}"
        if self.log_sink is not None:
            self.log_sink(line)

    def render(self, text: str) -> str:
        """Render ``{{name}}`` tokens from the static run-variable table."""
        return render_variables(text, self.run_vars)

    def channel_for(self, step: FctStep):
        """The bound channel or None (dialog-only steps)."""
        if step.resource.startswith("host") or (
                _route(step) == _ROUTE_CLI_RUN and not step.channel
                and step.params.get("host_cli")):
            key = "__host__"
        else:
            key = step.channel
        return self.channels.get(key)

    def effective_keywords(self, step: FctStep) -> tuple:
        """Sequence tables extended by the per-step entries (§1.3)."""
        return (list(self.keyword_pass) + list(step.expect_pass),
                list(self.keyword_fail) + list(step.expect_fail))


def _capture_loop(channel, pass_kw: list, fail_kw: list,
                  timeout_s: float, ctx: FctContext,
                  collected: list) -> FctOutcome:
    """Bounded drain (B4 §1.2): positive / negative / timeout.

    M78-3: while a POSITIVE keyword is still unmatched, a stretch of the
    app-level watchdog window without new bytes fails the step
    immediately (the PASS path is untouched - a match still wins the
    instant it arrives).

    WATCHDOG SCOPE: this loop only runs for positive-evidence waits, so
    it CAN fail a silent console / SSH / host-output step; rows that
    expect silence or an absence of errors are never routed here."""
    deadline = time.monotonic() + max(timeout_s, 0.0)
    last_data = time.monotonic()
    marker = _activity_marker(channel)
    stall_s = _watchdog_s(ctx)
    while True:
        try:
            got = channel.read_lines(max_lines=200, timeout_s=0.1)
        except ChannelClosed as exc:
            return FctOutcome(VERDICT_ERROR, f"channel error: {exc}",
                              list(collected))
        new_marker = _activity_marker(channel)
        if new_marker is not None and new_marker != marker:
            marker = new_marker
            last_data = time.monotonic()
        elif got and marker is None:
            last_data = time.monotonic()
        if got:
            collected.extend(got)
            ctx.log(f"capture {len(got)} line(s)")
            verdict, hit = judge_keywords(got, pass_kw, fail_kw)
            if verdict == VERDICT_FAIL:
                return FctOutcome(VERDICT_FAIL, f"negative keyword "
                                  f"'{hit}'", list(collected))
            if verdict == VERDICT_PASS:
                # grace re-drain: a trailing ERROR flips the verdict
                time.sleep(0.05)
                try:
                    extra = channel.read_lines(max_lines=200,
                                               timeout_s=0.05)
                except ChannelClosed as exc:
                    return FctOutcome(VERDICT_ERROR, f"channel error: "
                                      f"{exc}", list(collected))
                if extra:
                    collected.extend(extra)
                    v2, hit2 = judge_keywords(extra, pass_kw, fail_kw)
                    if v2 == VERDICT_FAIL:
                        return FctOutcome(VERDICT_FAIL,
                                          f"negative keyword '{hit2}'",
                                          list(collected))
                return FctOutcome(VERDICT_PASS, f"positive keyword "
                                  f"'{hit}'", list(collected))
        if stall_s > 0 and pass_kw \
                and (time.monotonic() - last_data) >= stall_s:
            reason = _watchdog_reason(stall_s, timeout_s)
            ctx.log(f"{reason} -> FAIL")
            return FctOutcome(VERDICT_FAIL, reason, list(collected))
        if timeout_s and time.monotonic() > deadline:
            return FctOutcome(VERDICT_FAIL, "timeout", list(collected))
        if not got:
            time.sleep(0.02)            # engines may poll real channels


#: M238 / M267: fat.py item status -> MTK row verdict.  A third-party
#: SKIP, WARN (advisory-only line such as a boot-log probe) or INFO
#: means "not a hard pass/fail judgement" and lands on MTK IGNORE, so
#: the Result column never shows WARN.
_FAT_STATUS_VERDICT = {
    "PASS": VERDICT_PASS,
    "FAIL": VERDICT_FAIL,
    "WARN": VERDICT_SKIP,
    "INFO": VERDICT_SKIP,
    "SKIP": VERDICT_SKIP,
}

#: worst-first ordering used when ONE row aggregates several items.
_FAT_SEVERITY = (VERDICT_ERROR, VERDICT_FAIL, VERDICT_WARN,
                 VERDICT_PASS, VERDICT_SKIP)


def _fat_norm(name: str) -> str:
    """Normalise a fat.py item name: case and inner spaces are cosmetic
    ("Board/SoC detection" vs "Board / SoC detection")."""
    return "".join(str(name).split()).lower()


def _fat_item_verdict(status: str) -> str:
    return _FAT_STATUS_VERDICT.get(str(status).upper(), VERDICT_ERROR)


def _fat_pick_names(step) -> list:
    """Items a row reads out of the run-scoped Summary table.

    ``params.fat_item`` is a comma separated string (or a YAML list) of
    fat.py Summary names; blank = the row does not pick.
    """
    raw = (step.params or {}).get("fat_item") if step is not None else None
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(v).strip() for v in raw if str(v).strip()]
    return [part.strip() for part in str(raw).split(",") if part.strip()]


def _fat_items_store(ctx, rows) -> dict:
    """Parse one Summary table into the item table and store it on the
    context so the following FAT rows can pick out of it."""
    items: dict = {}
    for idx, name, status, dur in rows:
        try:
            seconds = float(str(dur).rstrip("s"))
        except (TypeError, ValueError):
            seconds = 0.0
        label = str(name).strip()
        items[_fat_norm(label)] = {"index": idx, "name": label,
                                   "status": str(status).upper(),
                                   "duration_s": seconds}
    cache = getattr(ctx, "fat_cache", None)
    if isinstance(cache, dict):
        cache["rows"] = rows
        cache["items"] = items
    return items


def _fat_pick_outcome(names: list, items: dict) -> FctOutcome:
    """One row's verdict from the cached Summary items."""
    picked: list = []
    missing: list = []
    for raw in names:
        item = items.get(_fat_norm(raw))
        if item is None:
            missing.append(str(raw))
        else:
            picked.append(item)
    if not picked:
        return FctOutcome(
            VERDICT_ERROR,
            "fat.py Summary has none of: " + ", ".join(missing), [])
    if len(picked) == 1:
        item = picked[0]
        detail = (f"{item['status']} ({item['duration_s']:.2f}s)")
        if missing:
            detail += "; not in Summary: " + ", ".join(missing)
        return FctOutcome(_fat_item_verdict(item["status"]), detail, [])
    counts: dict = {}
    for item in picked:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    detail = f"{len(picked)} items: " + ", ".join(
        f"{k} {v}" for k, v in sorted(counts.items()))
    if missing:
        detail += "; not in Summary: " + ", ".join(missing)
    verdicts = [_fat_item_verdict(item["status"]) for item in picked]
    worst = min(verdicts, key=lambda v: _FAT_SEVERITY.index(v)
                if v in _FAT_SEVERITY else -1)
    sub_items = [{"label": item["name"], "status": item["status"],
                  "duration_s": item["duration_s"]} for item in picked]
    return FctOutcome(worst, detail, [], sub_items=sub_items)


def _fat_summary_complete(text: str) -> bool:
    """Cheap gate before the full regex sweep: a fat.py report is only
    complete once the table AND its Overall line are on screen."""
    return "Summary:" in text and "Overall result:" in text


def _fat_summary_outcome(text: str, ctx=None, step=None) -> FctOutcome:
    """parse_summary row (GUI work-flow parity): judge the captured
    fat.py Summary table.

    M238: the row that RUNS the suite stores the table on the context
    and returns its own item (``params.fat_item``); the following rows
    read the same table through :func:`_fat_pick_outcome`.  Without
    ``fat_item`` the row keeps the whole-suite behaviour (FAIL when any
    item FAILs, else PASS) and the per-item rows travel in
    ``sub_items`` for the GUI table (M107b).
    """
    from .fct_test_runner import parse_fat_summary
    rows = parse_fat_summary(text)
    if not rows:
        return FctOutcome(VERDICT_FAIL, "no fat.py Summary found", [])
    items = _fat_items_store(ctx, rows)
    names = _fat_pick_names(step)
    if names:
        return _fat_pick_outcome(names, items)
    counts: dict = {}
    sub_items: list = []
    for idx, name, status, dur in rows:
        counts[status] = counts.get(status, 0) + 1
        try:
            seconds = float(str(dur).rstrip("s"))
        except (TypeError, ValueError):
            seconds = 0.0
        sub_items.append({"label": f"{idx}. {name}",
                          "status": status, "duration_s": seconds})
    detail = f"{len(rows)} items: " + ", ".join(
        f"{k} {v}" for k, v in sorted(counts.items()))
    verdict = VERDICT_FAIL if counts.get("FAIL") else VERDICT_PASS
    return FctOutcome(verdict, detail, [], sub_items=sub_items)


def _regex_capture(channel, step: FctStep, ctx: FctContext) -> FctOutcome:
    """Console / host capture stage (M201 Node 06 semantics).

    * ``expect_fail`` wins immediately when it appears, including in
      the same output batch as a pass hit.
    * A hit in ``expect_pass`` returns PASS immediately, whether or not
      an ``expect_fail`` list is also configured.  Set
      ``params.hold_pass_until_timeout = True`` to keep watching for a
      later fail until the capture timeout (an opt-in observation
      window); an absent fail then returns the held PASS.
    * A fail-only capture returns PASS at the timeout when the unwanted
      message never appeared (no End Line is required any more).
    * An empty capture timeout (0 / blank) means wait forever; the
      operator Stop button ends the run.
    * The sequence-level keyword tables never judge a console row.
    """
    from .fct_test_runner import _pattern_hit, strip_sent_echo  # noqa: F401
    p = dict(step.params or {})
    pass_list = [str(k) for k in (step.expect_pass or []) if str(k)]
    fail_list = [str(k) for k in (step.expect_fail or []) if str(k)]
    pass_re = str(p.get("expect_pass_re", "") or "")
    fail_re = str(p.get("expect_fail_re", "") or "")
    if not pass_list and pass_re:
        pass_list = [pass_re]
    if not fail_list and fail_re:
        fail_list = [fail_re]
    pass_is_re = bool(p.get("expect_pass_is_regex", False))
    fail_is_re = bool(p.get("expect_fail_is_regex", False))
    case = bool(p.get("case_sensitive", True))
    end_line = str(p.get("capture_end_line", "") or "")
    is_expected = bool(p.get("capture_is_expected", True))
    end_is_re = pass_is_re if is_expected else fail_is_re
    if not (pass_list or fail_list or end_line):
        if p.get("setup_only"):
            return FctOutcome(VERDICT_SKIP,
                              "setup row: no judge configured", [])
        return FctOutcome(
            VERDICT_ERROR,
            "no capture keyword configured - add Expect pass / Expect "
            "fail, or mark the row Not test", [])
    # capture timeout is independent of the row's other phase budgets.
    raw_timeout = p.get("capture_timeout", None)
    if raw_timeout in (None, ""):
        capture_s = float(step.timeout_s or 0.0)
    else:
        try:
            capture_s = float(raw_timeout)
        except (TypeError, ValueError):
            capture_s = 0.0
    infinite = capture_s <= 0
    stall_s = _watchdog_s(ctx)
    budget_s = _step_budget(step)
    # A row that waits for an absent message (fail-only or both) is a
    # deliberate observation window, never a silence/stall defect.
    watchdog = (stall_s > 0 and bool(pass_list) and not fail_list
                and not bool(p.get("__watchdog_off"))
                and not infinite)
    collected: list = []
    deadline = None if infinite else time.monotonic() + capture_s
    last_data = time.monotonic()
    marker = _activity_marker(channel)
    held_pass: str | None = None
    hold_pass = bool(p.get("hold_pass_until_timeout", False))

    def _hit(patterns: list, is_re: bool, text: str) -> str | None:
        for pattern in patterns:
            if _pattern_hit(pattern, is_re, case, text):
                return pattern
        return None

    while True:
        try:
            got = channel.read_lines(max_lines=200, timeout_s=0.1)
        except ChannelClosed as exc:
            return FctOutcome(VERDICT_ERROR, f"channel error: {exc}",
                              list(collected))
        new_marker = _activity_marker(channel)
        if new_marker is not None and new_marker != marker:
            marker = new_marker
            last_data = time.monotonic()
        elif got and marker is None:
            last_data = time.monotonic()
        if got:
            collected.extend(got)
            text = _judge_text(collected, step)
            # M238: a parse_summary row judges on the COMPLETE table, not
            # on the Overall line first.  A suite run that ends FAIL must
            # still fill the run-scoped item table (the following FAT
            # rows read their own status out of it).
            if p.get("parse_summary") and _fat_summary_complete(text):
                from .fct_test_runner import parse_fat_summary
                if parse_fat_summary(text):
                    return _fat_summary_outcome(text, ctx, step)
            # Fail always wins, even after a held PASS.
            hit = _hit(fail_list, fail_is_re, text)
            if hit:
                return FctOutcome(VERDICT_FAIL,
                                  f"matched unwanted '{hit}'",
                                  list(collected))
            # M201: the positive hit is judged before the End Line,
            # so a pass printed on the same batch as the prompt is PASS,
            # never "End Line reached without ...".
            hit = _hit(pass_list, pass_is_re, text)
            if hit and not held_pass:
                if p.get("parse_summary"):
                    return _fat_summary_outcome(text, ctx, step)
                if not fail_list or not hold_pass:
                    return FctOutcome(VERDICT_PASS,
                                      f"matched '{hit}'",
                                      list(collected))
                held_pass = hit
                # Opt-in observation window: keep listening for a later fail.
                ctx.log(f"{step.name}: PASS '{hit}' held; watching for "
                        "an unwanted message until the capture timeout")
            if end_line and _pattern_hit(end_line, end_is_re, case, text):
                if is_expected and pass_list and not held_pass:
                    return FctOutcome(
                        VERDICT_FAIL,
                        f"End Line reached without '{pass_list[0]}'",
                        list(collected))
                if not is_expected:
                    return FctOutcome(
                        VERDICT_PASS,
                        "no unwanted message before End Line",
                        list(collected))
                if held_pass:
                    return FctOutcome(
                        VERDICT_PASS,
                        f"matched '{held_pass}' before End Line",
                        list(collected))
            elif not (pass_list or fail_list):
                if text.strip():
                    return FctOutcome(VERDICT_DONE, "output present",
                                      list(collected))
        if watchdog and (time.monotonic() - last_data) >= stall_s:
            reason = _watchdog_reason(stall_s, budget_s)
            if not _judge_text(collected, step).strip():
                ctx.log(f"{step.name}: {reason} -> ERROR")
                return FctOutcome(VERDICT_ERROR, reason, list(collected))
            ctx.log(f"{step.name}: {reason} -> FAIL")
            return FctOutcome(VERDICT_FAIL, reason, list(collected))
        if deadline is not None and time.monotonic() > deadline:
            # M238: a suite that printed its table but never reached the
            # Overall line still yields the per-item statuses.
            if p.get("parse_summary"):
                tail = _judge_text(collected, step)
                if _fat_summary_complete(tail):
                    from .fct_test_runner import parse_fat_summary
                    if parse_fat_summary(tail):
                        return _fat_summary_outcome(tail, ctx, step)
            if held_pass:
                return FctOutcome(VERDICT_PASS,
                                  f"matched '{held_pass}' (no fail within "
                                  f"{capture_s:g}s)",
                                  list(collected))
            if fail_list and not pass_list:
                # A fail-only row is PASS whenever the unwanted message
                # did not appear inside its timeout.  An optional End
                # Line only shortens the window; its absence at the
                # timeout is still a PASS.
                return FctOutcome(VERDICT_PASS,
                                  f"no unwanted message within "
                                  f"{capture_s:g}s", list(collected))
            if pass_list:
                # M201: the capture timeout is always a FAIL - the row
                # did not produce its verdict inside the window, whether
                # the console stayed silent or printed unrelated text.
                return FctOutcome(
                    VERDICT_FAIL,
                    f"TIMEOUT waiting for {pass_list[0]}",
                    list(collected))
            return FctOutcome(VERDICT_DONE, "capture window complete",
                              list(collected))
        if not got:
            time.sleep(0.02)


def _console_wait(channel, step: FctStep, ctx: FctContext,
                  pattern: str, timeout_s: float | None = None,
                  case_sensitive: bool = True,
                  name_suffix: str = "") -> FctOutcome:
    """WaitFor stage of an interact / dialog step (unified model).

    Bounded by ``params.wait_timeout`` (0 / blank = wait forever until
    the operator presses Stop); the pattern honours the row's Regex /
    Case sensitivity flags.  A
    non-PASS verdict means the awaited prompt never arrived, so the
    caller must NOT send the answer."""
    p = step.params
    # M83/C5: the WAIT stage is measured from the step start and is NOT
    # clamped by the row budget; it uses its own Wait timeout (fallback
    # the row timeout, then 30 s).  The send / capture stage keeps the
    # budget (``_step_budget``) and the stall watchdog.
    if timeout_s is not None:
        window = float(timeout_s)
    elif p.get("wait_timeout") is not None:
        window = float(p.get("wait_timeout") or 0.0)
    else:
        window = float(step.timeout_s or 30.0)
    # M78-3: operator dialogs are human waits - no stall watchdog there
    dialog = bool(p.get("console_dialog")
                  or _route(step) == _ROUTE_GUI_CONFIRM)
    wait_step = FctStep(
        name=f"{step.name} ({name_suffix or 'wait'})",
        category=CATEGORY_CONSOLE, type="serial",
        channel=step.channel,
        timeout_s=window,
        params={"fct_console": True, "kind": "wait",
                "expect_pass_re": pattern,
                "expect_pass_is_regex": bool(p.get("wait_is_regex")),
                "capture_is_expected": True,
                "capture_timeout": float(window),
                "wait_stage": True,
                "case_sensitive": bool(
                    case_sensitive and p.get("case_sensitive", True)),
                # M78-3: an operator dialog is a human wait - the app
                # watchdog must not fail its message-arrival phase.
                # M201: the wait stage has its own timeout, so the
                # stall watchdog must not turn a quiet wait into ERROR.
                "__watchdog_off": True})
    ctx.log(f"{step.name}: waiting for console message '{pattern}'")
    return _regex_capture(channel, wait_step, ctx)


def _judge_text(collected, step) -> str:
    """The text a row is judged on: its own echo removed (m119).

    The console echoes what was typed, so a marker string that appears
    inside the sent command satisfied ``expect_fail_re`` 3 s after send
    on the Windows rack - the row failed before the command ran.
    """
    from .fct_test_runner import strip_sent_echo
    sent = []
    payload = step.params.get("send")
    if payload:
        sent.append(str(payload))
    if getattr(step, "command", ""):
        sent.append(step.command)
    return strip_sent_echo("\n".join(collected), sent)


_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_PROMPT_ONLY_RE = re.compile(r"^\S+@\S+[#$]\s*$")
_FAIL_SUMMARY_LINE_MAX = 240


def _failure_log_summary(step: FctStep, outcome: FctOutcome) -> str:
    """One compact Event Log line for a FAIL with captured output.

    A matched fail keyword contributes the full matched line (so the
    reason text, e.g. ``WIFI_CONNECT_FAIL (profile 'router' is not
    configured yet)``, is visible without opening the DUT report).  A
    timeout / watchdog failure contributes the last three meaningful
    output lines instead.  Returns an empty string when there is no
    output to summarise.
    """
    if str((step.params or {}).get("fct_host_cmd") or "") != "":
        return ""            # host CLI path already logs its output tail
    if step.category == CATEGORY_CONSOLE and step.type == "cli":
        return ""            # same host CLI path under the Console.cli role
    raw = [str(line) for line in (outcome.lines or []) if str(line)]
    if not raw:
        return ""
    from .fct_test_runner import _pattern_hit, normalize_console_text
    if step.category == CATEGORY_CONSOLE and str(
            (step.params or {}).get("send") or "").strip():
        text = _judge_text(raw, step)
    else:
        text = "\n".join(raw)
    lines: list = []
    for item in normalize_console_text(text).splitlines():
        line = _ANSI_ESCAPE_RE.sub("", item)
        line = "".join(" " if ord(ch) < 32 and ch != "\t" else ch
                       for ch in line)
        line = re.sub(r"\s+", " ", line).strip()
        if not line or _PROMPT_ONLY_RE.match(line):
            continue
        if len(line) > _FAIL_SUMMARY_LINE_MAX:
            line = line[:_FAIL_SUMMARY_LINE_MAX - 3] + "..."
        if not lines or lines[-1] != line:
            lines.append(line)
    if not lines:
        return ""
    p = dict(step.params or {})
    fail_list = [str(k) for k in (step.expect_fail or []) if str(k)]
    fail_re = str(p.get("expect_fail_re", "") or "")
    if not fail_list and fail_re:
        fail_list = [fail_re]
    is_re = bool(p.get("expect_fail_is_regex", False))
    case = bool(p.get("case_sensitive", True))
    matched: list = []
    for line in lines:
        if any(_pattern_hit(pat, is_re, case, line) for pat in fail_list):
            if line not in matched:
                matched.append(line)
    if matched:
        return "FAIL log | " + " | ".join(matched[-2:])
    return "output tail | " + " | ".join(lines[-3:])


def _mark_channel(channel) -> None:
    """M76/D4: remember "now" on a channel so a send+capture row judges
    ONLY the bytes received after its command (a pre-run boot log must
    never satisfy the capture keyword)."""
    mark = getattr(channel, "mark", None)
    if callable(mark):
        try:
            mark()
        except Exception:                 # noqa: BLE001 - never abort
            pass


def _flush_channel(channel, ctx) -> int:
    """m118 §4: drop stale console bytes before a new command is sent.

    A slow echo from the PREVIOUS command can land inside the new
    step's capture window.  Reads pending lines until the channel has
    been quiet for ``FLUSH_QUIET_S`` (the serial-transfer drain shape),
    drops them and logs one INFO line when anything was dropped.
    """
    if str(getattr(channel, "kind", "") or "") == "virtual":
        # Virtual mode / the scripted test doubles queue their output
        # ahead of time (there is no arrival timing to drain) - flushing
        # them would eat the scripted reply.
        return 0
    dropped = 0
    now = time.monotonic
    quiet_until = now() + FLUSH_QUIET_S
    hard_deadline = now() + max(FLUSH_QUIET_S * 5, 1.0)
    while now() < quiet_until and now() < hard_deadline:
        try:
            got = channel.read_lines(max_lines=200, timeout_s=0.05)
        except ChannelClosed:
            break
        if got:
            dropped += len(got)
            quiet_until = now() + FLUSH_QUIET_S
        else:
            time.sleep(0.02)
    if dropped:
        ctx.log(f"flush {dropped} stale line(s) before send")
    return dropped


_PROMPT_TAIL = re.compile(r"[#$]\s*$")
IDLE_QUIET_S = 1.2
IDLE_TIMEOUT_S = 8.0


def _wait_console_idle(channel, step, ctx) -> bool:
    """m119/F: only type into a console that is back at its prompt.

    On the Windows rack the next row's command was written while the
    previous row's ``iperf3`` client still owned the tty: the echo
    appeared, the command never ran, and the row burned its whole
    budget.  The prompt proves the shell is free, so gate every send.
    Silence for ``IDLE_QUIET_S`` also counts as idle (a quiet prompt is
    indistinguishable from a quiet console) - the gate only blocks a
    console that is actively printing.
    """
    if str(getattr(channel, "kind", "") or "") not in ("serial", "ssh"):
        # virtual / host CLI channels: no tty queue to protect
        return True
    now = time.monotonic
    deadline = now() + IDLE_TIMEOUT_S
    quiet_until = now() + IDLE_QUIET_S
    while now() < deadline:
        try:
            got = channel.read_lines(max_lines=200, timeout_s=0.05)
        except ChannelClosed as exc:
            ctx.log(f"console idle probe failed: {exc}")
            return False
        for line in got or []:
            if _PROMPT_TAIL.search(str(line)):
                return True
        if got:
            quiet_until = min(now() + IDLE_QUIET_S, deadline)
        if now() >= quiet_until:
            return True
        time.sleep(0.02)
    return False


def _console_login(step: FctStep, ctx: FctContext,
                   channel) -> FctOutcome:
    """M76/D3: the operator-authored DUT login row.

    Wait ``login_prompt`` -> send ``user`` -> wait the password prompt
    -> send ``password`` (an empty password still sends ONE line
    break) -> PASS only when ``shell_prompt`` arrives.  The whole
    sequence is bounded by the row's wait window."""
    p = dict(step.params.get("fct_console_login") or {})
    login_prompt = str(p.get("login_prompt") or "login:")
    user = str(p.get("user") or "")
    password = str(p.get("password") or "")
    shell_prompt = str(p.get("shell_prompt") or "#")
    pass_prompt = str(p.get("password_prompt") or "pass")
    window = max(float(p.get("timeout_s") or step.timeout_s or 30.0), 0.1)
    deadline = time.monotonic() + window

    def _wait(pattern: str, label: str) -> FctOutcome:
        left = deadline - time.monotonic()
        if left <= 0:
            return FctOutcome(VERDICT_FAIL,
                              f"TIMEOUT before {label} '{pattern}'")
        return _console_wait(
            channel, step, ctx, pattern, timeout_s=left,
            case_sensitive=False, name_suffix=label)

    _line = console_line

    outcome = _wait(login_prompt, "login prompt")
    if outcome.verdict != VERDICT_PASS:
        return outcome
    ctx.log(f"console send: {user!r} (login user)")
    _mark_channel(channel)
    # a login prompt is interactive: write the answer immediately (no
    # quiet-window drain, which would swallow the password prompt)
    channel.write(_line(user))
    outcome = _wait(pass_prompt, "password prompt")
    if outcome.verdict != VERDICT_PASS:
        return outcome
    ctx.log("console send: password (hidden)")
    _mark_channel(channel)
    channel.write(_line(password))
    outcome = _wait(shell_prompt, "shell prompt")
    if outcome.verdict != VERDICT_PASS:
        return outcome
    return FctOutcome(VERDICT_PASS,
                      f"logged in - matched '{shell_prompt}'",
                      list(outcome.lines))


def _console_dialog(step: FctStep, ctx: FctContext) -> FctOutcome:
    """A Console-domain operator dialog (MessageOKtoConsole /
    MessageYesNotoConsole / MessageGoStoptoConsole, user direction
    2026-10-18).

    Phase 1: WAIT the expected console message (``params.wait_pattern``)
    on the step channel.  Phase 2: hand over to the bound confirm hook,
    which notifies the operator and sends y / n where the METHOD calls
    for it (the runner owns the send / verdict semantics)."""
    p = step.params
    pattern = str(p.get("wait_pattern") or "")
    if pattern:
        channel = ctx.channel_for(step)
        if channel is None:
            return FctOutcome(VERDICT_ERROR,
                              f"channel '{step.channel}' not bound")
        outcome = _console_wait(channel, step, ctx, pattern)
        if outcome.verdict != VERDICT_PASS:
            return FctOutcome(outcome.verdict,
                              f"wait for '{pattern}': {outcome.reason}",
                              list(outcome.lines))
    if ctx.human_confirm is None:
        return FctOutcome(VERDICT_ERROR, "no confirm hook bound")
    go = bool(ctx.human_confirm(step))
    ctx.log(f"human answer {'GO' if go else 'STOP'}")
    positive = VERDICT_DONE if step.category == CATEGORY_MESSAGE \
        else VERDICT_PASS
    return FctOutcome(positive if go else VERDICT_FAIL,
                      "human GO" if go else "human STOP")


def runner_for(ctx: FctContext):
    """A HostCliRunner bound to the context identity/log (host-side
    commands such as the own-Bluetooth-address lookup)."""
    from .host_cli import HostCliRunner
    return HostCliRunner(log_sink=ctx.log, station_id=ctx.station_id,
                         user=ctx.user)


def _is_lan_ipv4(tok: str) -> bool:
    """Legacy alias -> host_platform.is_lan_ipv4 (m23 single source)."""
    from .host_platform import is_lan_ipv4
    return is_lan_ipv4(tok)


def host_lan_ip(ctx: FctContext) -> str:
    """Best-effort Host PC LAN IPv4 - DELEGATES to
    :func:`mtkgui.engine.host_platform.host_lan_ip` (m23), which adds
    the Windows PowerShell / ipconfig branch.  Kept here so existing
    callers/tests are unchanged."""
    from .host_platform import host_lan_ip as _ip
    return _ip(ctx)


def _wifi_scan_targets(cfg: dict) -> list:
    """The Wi-Fi scan targets (AP + DUT) from the step config (M49b).

    A ``targets`` list wins (each ``{role, ssid, rssi_min}``); a legacy
    single-target config falls back to the AP SSID + ``rssi_min``."""
    out: list = []
    raw = cfg.get("targets")
    if isinstance(raw, list) and raw:
        for item in raw:
            item = dict(item or {})
            ssid = str(item.get("ssid") or "").strip()
            if not ssid:
                continue
            out.append({"role": str(item.get("role") or "DUT"),
                        "ssid": ssid,
                        "rssi_min": int(item.get("rssi_min", -60))})
        return out
    ssid = str(cfg.get("expected_ssid") or cfg.get("ssid") or "").strip()
    if ssid:
        out.append({"role": "AP", "ssid": ssid,
                    "rssi_min": int(cfg.get("rssi_min", -70))})
    return out


def _wifi_scan_host(step: FctStep, cfg: dict, ctx: FctContext) -> FctOutcome:
    """Host-side dual-target Wi-Fi RSSI scan (M49b).

    ``lswifi --json`` on Windows, CoreWLAN on macOS (via host_rf).  Each
    target judges against its OWN threshold; the verdict is PASS only
    when every target is found and within its threshold."""
    from . import host_rf
    targets = _wifi_scan_targets(cfg)
    if not targets:
        return FctOutcome(VERDICT_ERROR,
                          "no Wi-Fi scan target configured (AP SSID / "
                          "DUT SSID)")
    timeout_s = float(cfg.get("scan_timeout_s")
                      or step.timeout_s or 30.0)
    try:
        found = host_rf.wifi_scan(
            [t["ssid"] for t in targets],
            virtual=bool(cfg.get("virtual")),
            virtual_rssi=cfg.get("virtual_rssi"),
            timeout_s=timeout_s)
    except host_rf.HostRfError as exc:
        ctx.log(f"wifi scan failed: {exc}")
        return FctOutcome(VERDICT_ERROR, str(exc))
    parts: list = []
    ok = True
    for target in targets:
        rssi = found.get(target["ssid"])
        passed = rssi is not None and int(rssi) >= target["rssi_min"]
        ok = ok and passed
        reading = f"{rssi} dBm" if rssi is not None else "not found"
        parts.append(f'{target["role"]} "{target["ssid"]}": {reading} '
                     f'(min {target["rssi_min"]} dBm) '
                     f'{"PASS" if passed else "FAIL"}')
    detail = "; ".join(parts)
    if not ok:
        detail += (" - Check: target AP is powered and visible to the "
                   "host Wi-Fi adapter, SSID matches the active Router AP "
                   "profile, and signal is above the configured minimum")
    ctx.log(f"wifi scan: {detail}")
    return FctOutcome(VERDICT_PASS if ok else VERDICT_FAIL, detail,
                      [detail])


def _bt_rssi_host(step: FctStep, cfg: dict, ctx: FctContext) -> FctOutcome:
    """Host-side BLE RSSI scan (M49b) through ``bleak``.

    A missing target is an ERROR; a target that is configured but not
    broadcasting is a FAIL carrying the cause line."""
    from . import host_rf
    target = str(cfg.get("expected_name") or "").strip()
    if not target:
        return FctOutcome(VERDICT_ERROR,
                          "no Bluetooth target configured (DUT BT name)")
    timeout_s = float(cfg.get("rf_timeout_s")
                      or step.timeout_s or 10.0)
    # M120: a missed advertisement is a bench/timing event, not a DUT fault,
    # so give the scan a second look before declaring a FAIL (the row budget
    # must therefore exceed ONE scan, see the budget guard in run_step).
    attempts = max(1, int(cfg.get("scan_attempts", 2) or 1))
    rssi = None
    for attempt in range(1, attempts + 1):
        try:
            rssi = host_rf.bt_scan(
                target, virtual=bool(cfg.get("virtual")),
                virtual_rssi=cfg.get("virtual_rssi"), timeout_s=timeout_s)
        except host_rf.HostRfError as exc:
            ctx.log(f"BT scan failed: {exc}")
            return FctOutcome(
                VERDICT_ERROR,
                f"{exc}. Check: host Bluetooth adapter is enabled, the "
                "Python bleak package is installed, and the host can scan "
                "BLE devices.")
        if rssi is not None:
            break
        ctx.log(f"BT scan attempt {attempt}/{attempts}: "
                f'"{target}" not seen in {timeout_s:.0f}s')
        if attempt < attempts:
            time.sleep(2.0)
    if rssi is None:
        detail = (f'BT scan failed / DUT "{target}" not found '
                  "(is it broadcasting?) - Check: confirm the BT "
                  "discoverable step passed (BT_DISCOVERABLE_OK), host "
                  "Bluetooth is enabled, the DUT name matches, and the "
                  "board is within ~1 m of the host Bluetooth antenna")
        ctx.log(f"BT RSSI: {detail}")
        return FctOutcome(VERDICT_FAIL, detail, [detail])
    rssi_min = int(cfg.get("rssi_min", -70))
    passed = int(rssi) >= rssi_min
    detail = (f'BT "{target}": {rssi} dBm (min {rssi_min} dBm) '
              f'{"PASS" if passed else "FAIL"}')
    if not passed:
        detail += (f" - RSSI {rssi} dBm is below minimum {rssi_min} dBm. "
                   "Check: move the DUT closer to the host Bluetooth "
                   "antenna, remove metal obstruction, and re-run "
                   "discoverable before measuring")
    ctx.log(f"BT RSSI: {detail}")
    return FctOutcome(VERDICT_PASS if passed else VERDICT_FAIL, detail,
                      [detail])


def _apply_active_ap_wifi_cfg(cfg: dict, run_vars: dict | None) -> dict:
    """Overlay the Equipment ACTIVE AP profile onto a Wi-Fi RF step.

    The published release YAML may carry an older embedded SSID/password
    (or placeholders); the station's active Router AP profile is what the
    operator switched to on the Equipment page, so Wi-Fi RSSI/ping must
    follow it together with the connect_wifi.sh deployment.  Non-AP
    targets and every other RF key are left untouched.
    """
    values = dict(run_vars or {})
    ssid = str(values.get("router_ap_ssid") or "").strip()
    password = str(values.get("router_ap_password") or "")
    router_ip = str(values.get("router_ip") or "").strip()
    if ssid:
        cfg["ssid"] = ssid
        cfg["expected_ssid"] = ssid
        targets = cfg.get("targets")
        if isinstance(targets, list):
            for target in targets:
                if isinstance(target, dict) and \
                        str(target.get("role") or "").upper() == "AP":
                    target["ssid"] = ssid
        if "password" in cfg or "ssid_password" in cfg or \
                str(cfg.get("mode") or "") == "full_stack":
            cfg["password"] = password
            cfg["ssid_password"] = password
    if router_ip and str(cfg.get("mode") or "") in ("full_stack", "rssi_only"):
        cfg["ap_ip"] = router_ip
    return cfg


def _rf_success_detail(family: str, cfg: dict, items: dict) -> str:
    """Human-readable PASS line that names WHAT was measured."""
    if family == "wifi":
        ssid = str(cfg.get("ssid") or cfg.get("expected_ssid") or "")
        gw = str(cfg.get("ap_ip") or cfg.get("gateway") or "")
        parts = [f"Wi-Fi connect&ping PASS (SSID '{ssid}', gateway {gw})"]
        if items.get("rssi") is not None:
            parts.append(f"RSSI {items['rssi']} dBm (host Wi-Fi)")
        if items.get("loss_pct") is not None:
            parts.append(f"host ping loss {items['loss_pct']}%")
        if items.get("throughput") is not None:
            parts.append(f"throughput {items['throughput']} Mbps")
        return "; ".join(parts)
    return str(items)


def _rf_failure_detail(family: str, cfg: dict, items: dict,
                       lines: list) -> str:
    """Actionable FAIL line: measured values + what the operator checks."""
    if family == "wifi":
        ssid = str(cfg.get("ssid") or cfg.get("expected_ssid") or "")
        gw = str(cfg.get("ap_ip") or cfg.get("gateway") or "gateway")
        loss = items.get("loss_pct")
        rssi = items.get("rssi")
        detail = [f"Wi-Fi connect&ping FAIL (SSID '{ssid}', gateway {gw})"]
        if loss is not None:
            detail.append(f"host ping loss {loss}%")
        if rssi is not None:
            detail.append(f"host Wi-Fi RSSI {rssi} dBm")
        detail.append(
            "Check: host PC Wi-Fi adapter is connected to the active AP "
            "profile, the host can ping the gateway, the DUT obtained a "
            "192.x address from DHCP, and Windows firewall allows ICMP")
        return "; ".join(detail)
    mode = str(cfg.get("mode") or "")
    return (f"Bluetooth {mode or 'RF'} FAIL: {items}. Check: DUT is "
            "discoverable/advertising (BT_DISCOVERABLE_OK), host Bluetooth "
            "is enabled, the DUT name/address matches, and the devices are "
            "close enough (RSSI above minimum)")


def _run_rf_tool(step: FctStep, family: str, ctx: FctContext) -> FctOutcome:
    """B5 RF tool execution (spec 3.2 / 3.3): build the B4 adapter
    from the embedded config (params.fct_rf) with the platform's
    command set (m23: mac / windows via host_platform), run it, log
    every command line, map the verdict.  a2dp_sink routes the
    operator question through the confirm hook.

    M49b: the RSSI-only scans run on the HOST PC through ``host_rf``
    (lswifi / CoreWLAN / bleak) - the old Windows percentage
    approximation is gone.  full_stack / pair_connect / a2dp_sink keep
    the existing rf_adapters path."""
    if ctx.rf_demo:
        # headless demo: the SAME fct_rf routing, with the RF
        # environment simulated (no real access points in CI)
        summary = (f"{family} RF (demo) -> PASS")
        ctx.log(summary)
        return FctOutcome(VERDICT_PASS, summary, [summary])
    from .host_platform import (platform_key, wifi_backend_cmds,
                                bt_backend_cmds)
    from .rf_adapters import BluetoothAdapter, WifiAdapter, PlatformBackendMissing
    cfg = copy.deepcopy(step.params.get("fct_rf") or {})
    if family == "wifi" and not ctx.rf_demo:
        _apply_active_ap_wifi_cfg(cfg, ctx.run_vars)
        active_ssid = str(cfg.get("ssid") or "").strip()
        if active_ssid:
            ctx.log("WiFi uses active Equipment AP profile: "
                    f"SSID '{active_ssid}'")
    # M78-1/D3: the adapter's own (typed) timeout defaults to the ROW
    # budget - never a constant that silently shadows the declared row.
    if float(step.timeout_s or 0.0) > 0:
        cfg.setdefault("timeout_s", float(step.timeout_s))
        cfg.setdefault("iperf_timeout_s", float(step.timeout_s))
        cfg.setdefault("rf_timeout_s", float(step.timeout_s))
    runner = runner_for(ctx)
    try:
        if family == "wifi":
            # B5 rssi_only on a station-mode Linux DUT: the RSSI is read
            # ON THE DUT over the console (iw dev <interface> link) - a
            # host-side scan cannot see a station interface
            if step.params.get("rssi_via") == "dut_console" \
                    and cfg.get("mode") == "rssi_only":
                return _wifi_rssi_dut_console(step, cfg, ctx)
            if cfg.get("mode") == "rssi_only":
                return _wifi_scan_host(step, cfg, ctx)
            # B5 config key `ssid` -> adapter key `expected_ssid`
            rf = dict(cfg)
            rf.setdefault("expected_ssid", rf.get("ssid", ""))
            key = platform_key()
            rf_cfg = {"wifi": dict(
                rf, cmds={key: wifi_backend_cmds()})}
            out = WifiAdapter(rf_cfg, runner).run_test()
        else:
            if cfg.get("mode") == "rssi_only":
                return _bt_rssi_host(step, cfg, ctx)
            key = platform_key()
            rf_cfg = {"bluetooth": dict(
                cfg, cmds={key: bt_backend_cmds()})}
            adapter = BluetoothAdapter(rf_cfg, runner,
                                       human_confirm=ctx.human_confirm)
            out = adapter.run_test()
    except PlatformBackendMissing as exc:
        import sys
        if sys.platform == "win32":
            hint = (
                "Windows has no built-in classic-Bluetooth RSSI command; "
                "install a command-line scanner (e.g. BluetoothCL) and add "
                "a 'windows' backend, or run this RF step on macOS.")
        else:
            hint = "configure a command backend for this platform."
        ctx.log(f"{family} RF unavailable: {exc}")
        return FctOutcome(VERDICT_ERROR, f"{exc}. {hint}")
    items = out.get("items") or {}
    for line in out.get("lines", [])[:20]:
        ctx.log(f"{family}: {line}")
    ctx.log(f"{family} items: {items}")
    verdict = out.get("verdict")
    # Connect & Ping sub-test: PASS as soon as >=1 reply is received
    # (loss < 100%); the RSSI / 5%-loss gate of full_stack is not used.
    if family == "wifi" and cfg.get("any_reply"):
        loss = items.get("loss_pct")
        if loss is not None:
            verdict = "Pass" if float(loss) < 100.0 else "Fail"
            ctx.log(f"connect&ping: loss {loss}% -> {verdict} "
                    f"(>=1 reply rule)")
    passed = verdict == "Pass"
    if passed:
        reason = (_rf_success_detail(family, cfg, items)
                  if family == "wifi" else str(items))
    else:
        reason = _rf_failure_detail(family, cfg, items,
                                    out.get("lines", []))
    return FctOutcome(VERDICT_PASS if passed else VERDICT_FAIL,
                      reason, out.get("lines", []))


def _wifi_rssi_dut_console(step: FctStep, cfg: dict,
                           ctx: FctContext) -> FctOutcome:
    """M66 Wi-Fi verdict via the DUT console: the DUT is a STA, so its
    RSSI is read ON THE DUT (``iw dev <interface> link`` -> ``signal:
    -X dBm``) and judged against rssi_min.  When a DUT IP is configured
    the Host must also reach it - the verdict expresses the Host <-> DUT
    link, not the router AP."""
    import re
    channel = ctx.channels.get(step.channel)
    if channel is None:
        return FctOutcome(VERDICT_ERROR,
                          f"console channel '{step.channel}' not bound")
    interface = str(cfg.get("interface", "mlan0"))
    rssi_min = float(cfg.get("dut_rssi_min",
                             cfg.get("rssi_min", -60)))
    dut_ip = str(cfg.get("dut_ip") or "").strip()
    command = f"iw dev {interface} link"
    # M116: mark before sending - a previous step's leftovers (e.g.
    # "-sh: ACK: command not found") must never judge this row
    _mark_channel(channel)
    ctx.log(f"DUT: {command}")
    channel.write(command + "\n")
    deadline = time.monotonic() + max(step.timeout_s or 15.0, 1.0)
    collected: list = []
    while time.monotonic() < deadline:
        try:
            got = channel.read_lines(max_lines=200, timeout_s=0.1)
        except ChannelClosed as exc:
            return FctOutcome(VERDICT_ERROR, f"channel error: {exc}",
                              list(collected))
        collected.extend(got)
        text = "\n".join(collected)
        # judge only the reply to THIS command: the DUT echoes the
        # command back, so drop everything up to its last occurrence
        echo_at = text.rfind(command)
        reply = text[echo_at + len(command):] if echo_at >= 0 else text
        m = re.search(r"signal:\s*(-?[\d.]+)\s*dBm", reply)
        if m:
            rssi = float(m.group(1))
            ok = rssi >= rssi_min
            detail = f"DUT Wi-Fi RSSI {rssi} dBm vs min {rssi_min}"
            ctx.log(f"DUT Wi-Fi RSSI: {rssi} dBm (min {rssi_min})")
            if not ok:
                detail += (" - below minimum (weak signal). Check: move "
                           "the DUT closer to the router AP, avoid metal "
                           "enclosure / antenna obstruction, and confirm "
                           "the active Router AP profile on Equipment.")
            if dut_ip:
                from .host_platform import ping_host
                reachable = ping_host(dut_ip)
                ctx.log(f"Host -> DUT {dut_ip}: "
                        + ("reachable" if reachable else "no reply"))
                detail += (f"; Host -> DUT {dut_ip}: "
                           + ("reachable" if reachable
                              else "NO REPLY (link FAIL). Check: DUT IP is "
                              "on the same subnet as the host Wi-Fi adapter "
                              "and Windows firewall allows ICMP"))
                ok = ok and reachable
            return FctOutcome(
                VERDICT_PASS if ok else VERDICT_FAIL,
                detail, list(collected))
        # W3-2: an absent wireless interface is a capability problem, not
        # a deauthenticated station - ERROR, never the "not connected"
        # FAIL (the operator would chase an association that cannot exist)
        if re.search(r"No such device|command not found", reply,
                     re.IGNORECASE):
            return FctOutcome(
                VERDICT_ERROR,
                f"DUT Wi-Fi interface '{interface}' "
                "does not exist on the DUT (No such device) - set "
                "wifi.scan_via: host for a DUT without a WLAN module",
                list(collected))
        if re.search(r"not connected|No station|Invalid", reply,
                     re.IGNORECASE):
            return FctOutcome(
                VERDICT_FAIL,
                "DUT Wi-Fi not connected (mlan0 has no AP association). "
                "Check: re-run the Wi-Fi connect step, confirm the active "
                "Equipment > Router AP SSID/password and that the AP is in "
                "range; inspect 'iw dev mlan0 link' in Console.",
                list(collected))
        if not got:
            time.sleep(0.02)
    return FctOutcome(VERDICT_FAIL, "TIMEOUT waiting for Wi-Fi link "
                      "info (iw dev mlan0 link returned no RSSI). Check: "
                      "confirm Wi-Fi connect passed and run the command "
                      "manually in Console", list(collected))


def bind_sftp_channel(step: FctStep, ctx: FctContext,
                      endpoint: dict | None = None) -> bool:
    """Bind an SshFctChannel for an sftp step (M27 P8 / M77-4).

    Default (no ``endpoint``): the step carries its OWN ssh endpoint
    (``params.ssh_host`` / ``params.ssh_username``); the password comes
    from the credential layer (``fct_ssh_<host>``), never the YAML.
    M77-4: an explicit ``endpoint`` dict (``host`` / ``username`` /
    ``password``) lets the runner auto-bind to the DUT's Wi-Fi address
    (``fct_dut_ip``) with the ``equipment.dut.ssh`` values; an empty
    password is passed through as a real answer.

    Returns True when the channel was bound, False when no host is
    configured (the executor then reports a clean ERROR).
    """
    params = step.params or {}
    if endpoint is None:
        host = str(params.get("ssh_host") or "").strip()
        if not host:
            return False
        username = str(params.get("ssh_username") or "root")
        password = None                   # credential layer
    else:
        host = str(endpoint.get("host") or "").strip()
        if not host:
            return False
        username = str(endpoint.get("username") or "root")
        password = str(endpoint.get("password") or "")
    from .fct_channels import SshFctChannel
    ctx.channels[step.channel or "ssh"] = SshFctChannel(
        host=host, username=username,
        credential_ref=f"fct_ssh_{host}", password=password)
    return True


def _open_channel(step: FctStep, ctx: FctContext):
    """Bind the step channel; a host CLI step gets a fresh subprocess
    adapter (registered as __host__)."""
    ch = ctx.channel_for(step)
    if ch is None and _route(step) == _ROUTE_CLI_RUN \
            and step.params.get("host_cli"):
        ch = SubprocessFctChannel(timeout_s=step.timeout_s or 30.0,
                                  cwd=str(step.params.get("cwd", "")))
        ctx.channels["__host__"] = ch
    return ch


def _step_span_flags(step: FctStep) -> dict:
    """M51 §5: operator waits / deliberate delays are not stalls."""
    params = step.params or {}
    if "fct_delay_ms" in params:
        return {"no_slow": True}
    human = (_route(step) == _ROUTE_GUI_CONFIRM and not params.get("op")) \
        or bool(params.get("console_dialog")) \
        or (_route(step) == _ROUTE_MESSAGE_CHECK and not step.channel)
    return {"wait": True} if human else {}


def _transfer_span(kind: str, step: FctStep, fn) -> FctOutcome:
    """Wrap one host-side file transfer with its own timing span."""
    label = f"io: {kind} {step.name}"
    _span_begin(label, category="io")
    try:
        return fn()
    finally:
        _span_end(label)


def execute_fct_step(step: FctStep, ctx: FctContext) -> FctOutcome:
    """Execute ONE FctStep (the whole state machine incl. retries).

    Verdicts: PASS / FAIL (judged, timeout, human STOP) / ERROR
    (infrastructure) / SKIP (explicit params.skip).  EVERY outcome is
    logged with the identity fields (B4 §2 record points).
    """
    if step.params.get("skip"):
        ctx.log(f"{step.name}: SKIP (params.skip)")
        return FctOutcome(VERDICT_SKIP, "skipped by params")
    # M238: a FAT row with no command of its own reads its verdict out
    # of the ONE suite run of this session (the first FAT row runs the
    # whole script once and fills the cache).
    _fat_names = _fat_pick_names(step)
    if _fat_names and not str(step.params.get("send") or "").strip() \
            and not step.params.get("parse_summary"):
        _items = (getattr(ctx, "fat_cache", {}) or {}).get("items") or {}
        if not _items:
            ctx.log(f"{step.name}: no fat.py suite result in this run")
            return FctOutcome(
                VERDICT_ERROR,
                "the fat.py suite has not run in this run - start from the "
                "first FAT row", [])
        _out = _fat_pick_outcome(_fat_names, _items)
        if step.params.get("fat_confirm") and _out.verdict == VERDICT_PASS:
            # M238: the suite proved the aplay command ran; the operator
            # still has to say the tone was audible.
            ask = getattr(ctx, "human_confirm", None)
            if callable(ask) and not ask(step):
                ctx.log(f"{step.name}: operator did not confirm -> FAIL")
                return FctOutcome(
                    VERDICT_FAIL,
                    "operator did not confirm the hear/see check", [])
        ctx.log(f"{step.name}: {_out.verdict} (fat.py Summary: "
                f"{_out.reason})")
        return _out
    # M78-1: the ONE resolved budget, visible once per step.  A Delay is
    # a fixed wait with NO timeout of its own (M42/M35) - the wall does
    # not apply to it.
    budget_s = _step_budget(step)
    source = str(step.params.get("__budget_source") or "timeout_s")
    if "fct_delay_ms" in step.params:
        budget_s, source = 0.0, "delay (fixed wait)"
    if budget_s > 0:
        ctx.log(f"{step.name}: budget {budget_s:g}s (source {source})")
    else:
        ctx.log(f"{step.name}: budget unlimited (source {source})")
    # M120: a row budget that is not bigger than the sub-timeout it declares
    # can only ever end in "budget exceeded" - say so BEFORE the work starts
    # instead of reporting a bench/DUT problem afterwards.
    _declared_sub = 0.0
    _rf_cfg = step.params.get("fct_rf") or {}
    for _key in ("rf_timeout_s", "iperf_timeout_s", "pair_timeout"):
        try:
            _declared_sub = max(_declared_sub, float(_rf_cfg.get(_key) or 0.0))
        except (TypeError, ValueError):
            pass
    if budget_s > 0 and _declared_sub > 0 and budget_s <= _declared_sub + 1.0:
        ctx.log(f"{step.name}: WARNING budget {budget_s:g}s <= declared "
                f"sub-timeout {_declared_sub:g}s - raise the row timeout")
    _label = (f"testflow: fct step {step.category}.{step.type} "
              f"{step.name}")
    _span_begin(_label, category="testflow", **_step_span_flags(step))
    started = time.monotonic()
    try:
        ctx.log(f"{step.name}: start ({step.category}.{step.type})")
        if int(step.retries or 0):
            ctx.log(f"{step.name}: legacy retries={step.retries} ignored "
                    "(FCT retries are not supported)")
        outcome = _execute_once(step, ctx)
        # M78-2: the budget is a WALL - an overrun can never turn an
        # unjudged row into a product verdict.  m122/M220: a row that
        # already judged PASS or FAIL keeps its verdict; the wall only
        # stops retries and the post-verdict capture window, which may
        # end a few tenths of a second past the budget by design.
        elapsed = time.monotonic() - started
        if _over_budget(elapsed, budget_s):
            if (outcome.verdict in (VERDICT_PASS, VERDICT_FAIL)
                    and outcome.reason != "not executed"):
                # the row ran and judged, the wall only stops retries
                ctx.log(f"{step.name}: budget exceeded {elapsed:.1f}s > "
                        f"{budget_s:g}s - row already judged "
                        f"{outcome.verdict}")
            else:
                ctx.log(f"{step.name}: budget exceeded: {elapsed:.1f}s > "
                        f"{budget_s:g}s -> ERROR")
                outcome = FctOutcome(
                    VERDICT_ERROR,
                    f"budget exceeded {elapsed:.1f}s > {budget_s:g}s "
                    "(no verdict)",
                    list(getattr(outcome, "lines", []) or []))
        ctx.log(f"{step.name}: verdict {outcome.verdict} ({outcome.reason})")
        if outcome.verdict == VERDICT_FAIL:
            summary = _failure_log_summary(step, outcome)
            if summary:
                ctx.log(f"{step.name}: {summary}")
        return outcome
    finally:
        _span_end(_label)


def _flash_once(step: FctStep, ctx: FctContext) -> FctOutcome:
    """A FLASH step is item-driven (node 03) or legacy slot-driven.

    New rows carry ``params.firmware_item``; legacy rows keep
    ``params.slot`` + ``ctx.firmware.<slot>``.  The shared executor
    records every run in ``ctx.flash_logs`` for the DUT report.
    """
    params = dict(step.params or {})
    item = params.get("firmware_item")
    if isinstance(item, dict) and item:
        return _flash_item_once(step, ctx, item)
    if (step.category == CATEGORY_EXTERNAL_GUI
            and step.type == "flash"):
        manual_path = str(params.get("flash_gui_path")
                          or params.get("tool") or "").strip()
        if manual_path:
            return _flash_gui_tool_once(step, ctx, manual_path)
    slot = str(params.get("slot") or "fat")
    fw = dict((ctx.firmware or {}).get(slot) or {})
    if fw.get("enabled") is False:
        ctx.log(f"firmware slot '{slot}' is disabled")
        return FctOutcome(VERDICT_FAIL,
                          f"firmware slot '{slot}' is disabled")
    default_method = ("gui" if step.category == CATEGORY_EXTERNAL_GUI
                      else (params.get("flash_mode") or "cli"))
    method = str(fw.get("method") or default_method)
    if method == "gui":
        return _flash_gui_once(step, ctx, fw)
    return _flash_cli_once(step, ctx, fw, slot)


def _record_flash(ctx: FctContext, step: FctStep, item: dict,
                  result: dict) -> None:
    """Append one flash run in FCT sequence order (DUT report source)."""
    entry = dict(result)
    entry["name"] = str(item.get("name") or step.name)
    entry["fct_name"] = step.name
    entry["method"] = str(item.get("method") or "cli")
    entry["operator_message"] = str(item.get("operator_message") or "")
    entry["item"] = dict(item)
    try:
        ctx.flash_logs.append(entry)
    except Exception:      # noqa: BLE001 - a report list never fails a step
        pass


def _flash_item_once(step: FctStep, ctx: FctContext,
                     item: dict) -> FctOutcome:
    """Run one node-03 item through the shared Test/FCT executor."""
    from .firmware_flash import run_item

    message = str(item.get("operator_message") or "").strip()

    def _confirm(_item):
        if ctx.human_confirm is None:
            return False
        return bool(ctx.human_confirm(step))

    def _guard(_item):
        if ctx.gui_guard is None:
            return "continue"
        return ctx.gui_guard(step,
                             str((_item.get("gui") or {}).get("tool_path")
                                 or ""))

    gui = str(item.get("method") or "") == "gui"

    def _verdict(_item):
        if ctx.flash_verdict is not None:
            return bool(ctx.flash_verdict(step))
        if ctx.human_confirm is None:
            return False
        return bool(ctx.human_confirm(step))

    result = run_item(item, confirm=_confirm if message else None,
                      guard=_guard if gui else None,
                      verdict_confirm=_verdict if gui else None,
                      log_sink=ctx.log,
                      timeout_s=float(step.timeout_s or 30.0))
    _record_flash(ctx, step, item, result)
    verdict = str(result.get("verdict") or VERDICT_ERROR)
    reason = str(result.get("reason") or "")
    ctx.log(f"{step.name}: {verdict} ({reason})")
    return FctOutcome(verdict, reason,
                      list(result.get("lines") or []))


def _flash_cli_once(step: FctStep, ctx: FctContext, fw: dict,
                    slot: str) -> FctOutcome:
    """Legacy CLI flash over the step channel."""
    cli = dict(fw.get("cli") or {})
    command = str(cli.get("command") or step.command or "")
    if not command.strip():
        return FctOutcome(VERDICT_ERROR,
                          f"flash slot '{slot}': no command configured")
    pass_kw = list(cli.get("pass_keywords") or step.expect_pass or [])
    fail_kw = list(cli.get("fail_keywords") or step.expect_fail or [])
    channel = _open_channel(step, ctx)
    if channel is None:
        return FctOutcome(VERDICT_ERROR,
                          f"channel '{step.channel}' not bound")
    ctx.log(f"flash cli: {command}")
    _mark_channel(channel)
    channel.write(command)
    return _capture_loop(channel, pass_kw, fail_kw,
                         step.timeout_s or 30.0, ctx, [])



def _flash_gui_tool_once(step: FctStep, ctx: FctContext,
                         tool_path: str) -> FctOutcome:
    """Launch (or reuse) one GUI tool, then take the operator answer."""
    tool_path = str(tool_path or "").strip()
    if tool_path:
        from .fct_test_runner import _flash_gui_process_running
        from .flash_tool import launch_tool_gui
        if not _flash_gui_process_running(tool_path):
            started, detail = launch_tool_gui(tool_path)
            if not started:
                return FctOutcome(VERDICT_FAIL,
                                  f"flash GUI launch failed: {detail}")
            ctx.log(f"flash GUI {detail}")
    # Legacy slot-driven GUI flash keeps the historical Go / Stop
    # contract.  Node-03 item-driven flash uses the formal PASS / FAIL
    # verdict in ``_flash_item_once``.
    if ctx.human_confirm is None:
        return FctOutcome(VERDICT_ERROR, "no confirm hook bound")
    go = bool(ctx.human_confirm(step))
    return FctOutcome(VERDICT_PASS if go else VERDICT_FAIL,
                      "human GO" if go else "human STOP")


def _flash_gui_once(step: FctStep, ctx: FctContext,
                    fw: dict) -> FctOutcome:
    """GUI flash from the legacy slot: use its GUI path."""
    gui = dict(fw.get("gui") or {})
    return _flash_gui_tool_once(step, ctx,
                                str(gui.get("tool_path") or ""))


def _render_object(value, ctx):
    """Recursively render strings inside a step parameter structure."""
    if isinstance(value, str):
        return ctx.render(value)
    if isinstance(value, list):
        return [_render_object(item, ctx) for item in value]
    if isinstance(value, dict):
        return {key: _render_object(item, ctx)
                for key, item in value.items()}
    return value


def _render_step_variables(step: FctStep, ctx: FctContext) -> FctStep:
    """Return a copy of *step* with ``{{name}}`` tokens rendered.

    Rendering happens before the route dispatch so every flow (console
    send, host CLI, SFTP path, flash item, RF config) sees the same run
    variables.  The original step is never mutated: retries and teardown
    must start from the authored YAML every time.
    """
    if not ctx.run_vars:
        return step
    rendered = copy.deepcopy(step)
    rendered.command = ctx.render(rendered.command)
    rendered.expect_pass = [ctx.render(item)
                            for item in rendered.expect_pass]
    rendered.expect_fail = [ctx.render(item)
                            for item in rendered.expect_fail]
    rendered.params = _render_object(rendered.params, ctx)
    return rendered


def _host_capture_outcome(step: FctStep, lines: list,
                          exit_code: int) -> FctOutcome | None:
    """Judge a finished HOST command's output (Console CLI template).

    Returns None when the row has no capture stage, so the caller keeps
    the legacy exit-code decision.  A fail keyword wins; a pass-only
    row requires a hit; a fail-only row passes when the unwanted text
    never appeared.
    """
    p = dict(step.params or {})
    capture_enabled = p.get("capture_enabled")
    if capture_enabled is None:
        # A legacy host CLI row that declares keywords is a capture row;
        # a setup row with none stays DONE.
        capture_enabled = bool(step.expect_pass or step.expect_fail or
                               p.get("expect_pass_re") or
                               p.get("expect_fail_re"))
    if not bool(capture_enabled):
        return None
    from .fct_test_runner import _pattern_hit
    text = "\n".join(str(line) for line in (lines or []))
    pass_list = [str(k) for k in (step.expect_pass or []) if str(k)]
    fail_list = [str(k) for k in (step.expect_fail or []) if str(k)]
    pass_re = str(p.get("expect_pass_re", "") or "")
    fail_re = str(p.get("expect_fail_re", "") or "")
    if not pass_list and pass_re:
        pass_list = [pass_re]
    if not fail_list and fail_re:
        fail_list = [fail_re]
    pass_is_re = bool(p.get("expect_pass_is_regex", False))
    fail_is_re = bool(p.get("expect_fail_is_regex", False))
    case = bool(p.get("case_sensitive", True))
    for pattern in fail_list:
        if _pattern_hit(pattern, fail_is_re, case, text):
            return FctOutcome(VERDICT_FAIL,
                              f"matched unwanted '{pattern}'",
                              list(lines or []))
    if exit_code != 0:
        return FctOutcome(VERDICT_FAIL,
                          f"command failed: exit code {exit_code}",
                          list(lines or []))
    for pattern in pass_list:
        if _pattern_hit(pattern, pass_is_re, case, text):
            return FctOutcome(VERDICT_PASS,
                              f"matched '{pattern}'", list(lines or []))
    if fail_list and not pass_list:
        return FctOutcome(VERDICT_PASS,
                          "no unwanted message in the command output",
                          list(lines or []))
    if pass_list:
        return FctOutcome(VERDICT_FAIL,
                          f"expected '{pass_list[0]}' not found",
                          list(lines or []))
    return FctOutcome(VERDICT_DONE, "command output present",
                      list(lines or []))


def _execute_once(step: FctStep, ctx: FctContext) -> FctOutcome:
    """One attempt, dispatched by the category/type route (B4 §2)."""
    step = _render_step_variables(step, ctx)
    pass_kw, fail_kw = ctx.effective_keywords(step)

    if _route(step) == _ROUTE_OPERATION:
        # standard operation row (Power On/Off, Reset Instruments,
        # fixture clamp/lock) - drive the instrument gateway, never an
        # operator dialog.
        op_name = step.params.get("op")
        if ctx.run_op is None:
            return FctOutcome(VERDICT_ERROR,
                              f"standard op {op_name!r}: no op runner")
        from .steps import OP_STEPS
        op_params = dict(OP_STEPS.get(op_name, {}))
        op_params.update({k: v for k, v in step.params.items()
                          if k != "op"})
        ctx.log(f"standard op: {op_name}")
        verdict = ctx.run_op(op_name, op_params)
        if verdict == "Done":
            # M201: a standard operation completed; it is not a DUT test.
            return FctOutcome(VERDICT_DONE, f"{op_name}: {verdict}")
        if verdict == "Fail":
            # M38: a failed fixture expectation is a test FAIL
            return FctOutcome(VERDICT_FAIL, f"{op_name}: {verdict}")
        return FctOutcome(VERDICT_ERROR, f"{op_name}: {verdict}")

    if _route(step) == _ROUTE_FLASH:
        return _flash_once(step, ctx)

    if _route(step) == _ROUTE_GUI_CONFIRM:
        if step.params.get("console_dialog"):
            # Console-domain operator dialog (user direction 2026-10-18):
            # WAIT the expected console message first, THEN ask
            return _console_dialog(step, ctx)
        if (step.category == CATEGORY_EXTERNAL_GUI
                and step.type == "flash"
                and not step.params.get("firmware_item_id")
                and bool(str(step.params.get("flash_gui_path")
                             or step.params.get("tool") or "").strip())):
            # Flash_GUI row (M33): launch (or reuse) the third-party
            # flash GUI on the HOST PC before the Go / Stop prompt.
            # params.tool is the legacy spelling; flash_gui_path is the
            # canonical field written by the Node 06 editor.
            path = str(step.params.get("flash_gui_path")
                       or step.params.get("tool") or "").strip()
            if not path:
                return FctOutcome(
                    VERDICT_FAIL,
                    "Flash Tool Path is not configured for this manual "
                    "ExternalGui.flash row")
            from .fct_test_runner import _flash_gui_process_running
            if _flash_gui_process_running(path):
                ctx.log("flash GUI already running - reusing running GUI "
                        "(no relaunch)")
            else:
                from .flash_tool import launch_tool_gui
                started, detail = launch_tool_gui(path)
                if not started:
                    return FctOutcome(VERDICT_FAIL,
                                      f"flash GUI launch failed: {detail}")
                ctx.log(f"flash GUI {detail}")
        if ctx.human_confirm is None:
            return FctOutcome(VERDICT_ERROR, "no confirm hook bound")
        ctx.log("waiting for human confirmation")
        go = bool(ctx.human_confirm(step))
        ctx.log(f"human answer {'GO' if go else 'STOP'}")
        positive = VERDICT_DONE if step.category == CATEGORY_MESSAGE \
            else VERDICT_PASS
        return FctOutcome(
            positive if go else VERDICT_FAIL,
            "human GO" if go else "human STOP")

    if _route(step) == _ROUTE_MESSAGE_CHECK:
        channel = ctx.channel_for(step)
        # M78-4: the run-start clear pins every channel read offset to
        # 0, so console expectations can only see bytes produced during
        # THIS run (never a previous run's or a manual session's text).
        # SSH file-transfer rows (sftp_put / sftp_get) run over the SSH
        # channel's SFTP endpoint.  A successful sftp_get ALSO removes
        # the DUT-side file so stale results can never leak into the
        # next run (2026-10-27 user direction: fetch fat_result.json /
        # fat.log into DUT Report, then clear them on the DUT).
        if (step.params.get("kind") in ("sftp_put", "sftp_get")
                or step.params.get("action") in ("sftp_put", "sftp_get")):
            if channel is None:
                # M77-4: no serial fallback and no silent retry - the
                # runner carries the exact bind failure reason
                # M83/C7: an unbound SFTP row names the SSH requirement.
                reason = str(step.params.get("ssh_bind_error") or "")
                return FctOutcome(
                    VERDICT_ERROR,
                    reason or (f"no usable SSH channel — the SFTP step "
                               f"needs '{step.channel}' connected in the "
                               f"Console panel"))
            return _transfer_span(
                str(step.params.get("kind")), step,
                lambda: _run_sftp(step, ctx, channel))
        if channel is None:
            # channel-less message check = the operator-confirmed row
            # (MessageOK semantics through the confirm hook)
            if ctx.human_confirm is None:
                return FctOutcome(VERDICT_ERROR, f"channel "
                                  f"'{step.channel}' not bound")
            ok = bool(ctx.human_confirm(step))
            ctx.log(f"human answer {'OK' if ok else 'STOP'}")
            positive = VERDICT_DONE if step.category == CATEGORY_MESSAGE \
                else VERDICT_PASS
            return FctOutcome(
                positive if ok else VERDICT_FAIL,
                "human OK" if ok else "human STOP")
        # B5: console steps use the REGEX/own-keyword judge - the
        # global keyword tables must NOT judge raw DUT output (a boot
        # log contains 'timeout'/'error' words -> false negatives)
        if step.params.get("fct_console"):
            # M76/D3: the operator-authored DUT login row
            if step.params.get("fct_console_login"):
                return _console_login(step, ctx, channel)
            if step.params.get("confirm_enabled"):
                # LEGACY marker (published before the unified model):
                # the implicit popup is gone - such a row must be
                # normalized into an explicit `dialog` step at load
                # (fct_build.normalize_fct_steps).  Never pop silently.
                ctx.log("legacy implicit confirm ignored - use an "
                        "explicit dialog step")
            # ONE step, up to three stages (M201 Node 06):
            # WaitFor -> Send -> Capture.  At least one stage is enabled
            # by the editor; a wait-only row is DONE when the prompt
            # arrives, a send-only row is DONE when the write succeeds.
            wait_pattern = str(step.params.get("wait_pattern") or "")
            wait_enabled = bool(step.params.get("wait_enabled")) \
                and bool(wait_pattern)
            send_enabled = bool(step.params.get("send_enabled", True))
            capture_enabled = bool(step.params.get("capture_enabled", True))
            has_send = "send" in step.params
            if wait_enabled:
                outcome = _console_wait(channel, step, ctx, wait_pattern)
                if outcome.verdict != VERDICT_PASS:
                    return outcome
                if not send_enabled and not capture_enabled:
                    return FctOutcome(VERDICT_DONE,
                                      f"wait matched '{wait_pattern}'",
                                      list(outcome.lines))
            if has_send:
                # Respect send_enabled.  A truly empty send ('') must NOT
                # emit a bare newline: a stray newline left in the tty input
                # queue is consumed by the DUT script's later input() (bug
                # 2026-10-28: the MQS Yes/No dialog was still open while
                # fat.py read that stray newline and ran on).  A bare "\r"
                # is the one deliberate exception - Boot wait uses it to
                # make the login prompt re-print itself (verified on
                # FRDM-IMX93: enter at `login:` re-echoes the banner).
                _send_text = str(step.params.get("send") or "")
                if send_enabled and \
                        (_send_text.strip() or
                         _send_text in ("\r", "\n", "\r\n")):
                    ctx.log(f"console send: {_send_text!r}")
                    # m119/F: never type into a console that still runs
                    # a command (a hung client ate a row's whole budget)
                    if not _wait_console_idle(channel, step, ctx):
                        return FctOutcome(
                            VERDICT_ERROR,
                            "console busy: previous command still running",
                            [])
                    # M76/D4: the capture stage must judge only bytes
                    # received AFTER this command - a pre-run boot log
                    # can never satisfy the expected keyword
                    _mark_channel(channel)
                    _flush_channel(channel, ctx)
                    from .serial_transport import apply_send_hardening
                    send_s = float(step.params.get("send_timeout") or 0.0)
                    try:
                        _call_with_timeout(
                            apply_send_hardening, send_s,
                            channel, console_line(_send_text))
                    except SftpTimeout as exc:
                        return FctOutcome(
                            VERDICT_FAIL,
                            f"send timeout: {exc}", [])
                else:
                    ctx.log("console send skipped "
                            f"(send_enabled={send_enabled}, "
                            f"send={_send_text!r})")
                if not capture_enabled:
                    return FctOutcome(VERDICT_DONE,
                                      "command sent", [])
            if capture_enabled:
                return _regex_capture(channel, step, ctx)
            # A row with no active phase is a configuration error.
            return FctOutcome(VERDICT_ERROR,
                              "no Wait / Send / Capture stage enabled", [])
        if not pass_kw and not fail_kw:
            return FctOutcome(VERDICT_FAIL, "no keywords configured")
        return _capture_loop(channel, pass_kw, fail_kw,
                             step.timeout_s or 30.0, ctx, [])

    if _route(step) == _ROUTE_CLI_RUN:
        channel = _open_channel(step, ctx)
        if channel is None:
            return FctOutcome(VERDICT_ERROR, f"channel '{step.channel}' "
                              "not bound")
        ctx.log(f"command sent: {step.command}")
        # M76/D4: judge only the output produced by THIS command
        _mark_channel(channel)
        _flush_channel(channel, ctx)
        channel.write(step.command)
        outcome = _capture_loop(channel, pass_kw, fail_kw,
                                step.timeout_s or 30.0, ctx, [])
        # joint judgement with the exit code (host CLI only, B4 §4)
        exit_code = getattr(channel, "exit_code", None)
        if exit_code is not None and exit_code != 0 \
                and outcome.verdict == VERDICT_PASS:
            outcome.verdict = VERDICT_FAIL
            outcome.reason = f"exit code {exit_code}"
        return outcome

    if _route(step) == _ROUTE_EXTERNAL_TOOL:
        # Delay row (M42/M35): a plain fixed wait that ALWAYS waits the
        # full requested time - the Timeout column is not a budget for a
        # Delay (signed-off historic rule); M78 leaves it untouched.
        if "fct_delay_ms" in step.params:
            import time as _time
            wait_ms = max(0, int(step.params.get("fct_delay_ms") or 0))
            ctx.log(f"delay: waiting {wait_ms} ms")
            _time.sleep(wait_ms / 1000.0)
            return FctOutcome(VERDICT_DONE,
                              f"Done - waited {wait_ms} ms")
        # B5 addendum: DUT-side connectivity / throughput / BT data-path
        # steps (run over the console via the dut_* primitives)
        channel = ctx.channels.get(step.channel)
        # Serial asset provisioning: push local scripts / the board-test
        # package to a freshly flashed DUT that has none of them, verify
        # by MD5 and unzip archives (long operation -> foreground bar).
        if step.params.get("fct_serial_push"):
            return _transfer_span(
                "serial push", step,
                lambda: _run_serial_push(step, ctx, channel))
        # M46: Serial Push/Pull over the console (chunked base64 + ACK).
        if step.params.get("fct_serial_transfer"):
            return _transfer_span(
                "serial transfer", step,
                lambda: _run_serial_transfer(step, ctx, channel))
        # host CLI row: run a command ON THE HOST PC (test station
        # shell, e.g. start/stop the local iperf3 server); PASS =
        # exit code 0.  No DUT console involved.
        if step.params.get("fct_host_cmd") is not None:
            import sys
            p = step.params["fct_host_cmd"]
            cmd = str(p.get("cmd") or "")
            if sys.platform == "win32" and str(p.get("cmd_windows") or ""):
                cmd = str(p["cmd_windows"])
            if not cmd.strip():
                return FctOutcome(VERDICT_ERROR,
                                  "host CLI row: no command configured")
            # action-registry args: a project may pin the working dir
            # (cwd) and the timeout per step; defaults = historic
            # behaviour (process CWD, step timeout)
            from ..gui.yamlbuild.fct_build import action_args
            args = action_args(step)
            # M83/C6: the row's Working directory (Console_cli editor)
            # wins; the legacy args["cwd"] stays readable.
            res = runner_for(ctx).run(
                cmd, timeout_s=float(step.timeout_s or 30.0),
                cwd=str(p.get("cwd") or args.get("cwd") or ""),
                idle_timeout=bool(step.params.get("idle_timeout", False)))
            out = _host_capture_outcome(step, res.lines, res.exit_code)
            tail = " | ".join(l.strip() for l in res.lines[-3:]
                              if l.strip())
            detail = f"{cmd} -> rc={res.exit_code}"
            if tail:
                detail += f" | {tail}"
            ctx.log(f"host cli: {detail}")
            if out is not None:
                out.reason = (out.reason + " | " + detail).strip(" |")
                return out
            if res.exit_code != 0:
                return FctOutcome(VERDICT_FAIL,
                                  f"command failed: {detail}")
            return FctOutcome(VERDICT_DONE, detail)
        if step.category == CATEGORY_CONSOLE and step.type == "cli":
            # M160: Console.cli is the CLI burn path (e.g. uuu.exe) -
            # it runs ON THE HOST PC, exactly like a host CLI row.
            # New node-03 items carry the full item snapshot.
            item = (step.params or {}).get("firmware_item")
            if isinstance(item, dict) and item:
                return _flash_item_once(step, ctx, item)
            cmd = str(step.command or "").strip()
            if not cmd:
                return FctOutcome(VERDICT_ERROR,
                                  "Console.cli row: no command configured")
            res = runner_for(ctx).run(
                cmd, timeout_s=float(step.timeout_s or 30.0),
                cwd=str(step.params.get("cwd") or ""))
            out = _host_capture_outcome(step, res.lines, res.exit_code)
            tail = " | ".join(l.strip() for l in res.lines[-3:]
                              if l.strip())
            detail = f"{cmd} -> exit code {res.exit_code}"
            if tail:
                detail += f" | {tail}"
            ctx.log(f"cli: {detail}")
            if out is not None:
                out.reason = (out.reason + " | " + detail).strip(" |")
                return out
            if res.exit_code != 0:
                return FctOutcome(VERDICT_FAIL,
                                  f"command failed: {detail}")
            return FctOutcome(VERDICT_DONE, detail)
        if step.params.get("fct_wifi_ping") and channel is not None:
            from .fct_test_runner import ConsoleSerialShim, dut_wifi_ping
            p = step.params["fct_wifi_ping"]
            verdict, detail = dut_wifi_ping(
                ConsoleSerialShim(channel), p["gateway"], p["count"],
                p["loss_max"])
            ctx.log(f"DUT ping: {detail}")
            return FctOutcome(_dut_verdict(verdict), detail)
        if step.params.get("fct_wifi_iperf") and channel is not None:
            from .fct_test_runner import ConsoleSerialShim, dut_wifi_iperf
            p = step.params["fct_wifi_iperf"]
            server_ip = p.get("server_ip") or host_lan_ip(ctx)
            if not server_ip:
                return FctOutcome(
                    VERDICT_ERROR,
                    "iperf: cannot determine host server IP (set it in "
                    "the Wi-Fi iPerf config)")
            # m119/D: no listener = no measurement.  Guarantee the host
            # server before the DUT client is started, otherwise the row
            # is an ERROR about the bench (never a DUT FAIL).
            from .iperf_server import ensure_server
            server_err = ensure_server(server_ip, log=ctx.log)
            if server_err:
                ctx.log(f"DUT iperf: {server_err}")
                return FctOutcome(VERDICT_ERROR, server_err)
            verdict, detail = dut_wifi_iperf(
                ConsoleSerialShim(channel), p["tool"], server_ip,
                p["min_mbps"], p.get("duration", 10))
            ctx.log(f"DUT iperf: {detail}")
            return FctOutcome(_dut_verdict(verdict), detail)
        if step.params.get("fct_bt_l2ping") and channel is not None:
            from .fct_test_runner import (ConsoleSerialShim, dut_bt_l2ping)
            verdict, detail = dut_bt_l2ping(
                ConsoleSerialShim(channel), runner_for(ctx),
                step.params["fct_bt_l2ping"]["count"])
            ctx.log(f"DUT l2ping: {detail}")
            return FctOutcome(_dut_verdict(verdict), detail)
        # B5: RF tool steps (wifi / bluetooth) run through the B4
        # adapters - the sub-config travels in params.fct_rf
        family = str(step.params.get("tool_family", "")).lower()
        if family in ("wifi", "bluetooth") and step.params.get("fct_rf"):
            return _run_rf_tool(step, family, ctx)
        # D1-A: same machinery — command (if any) then optional human
        # confirm (params.confirm) with keyword capture in between.
        if step.command:
            channel = _open_channel(step, ctx)
            if channel is None:
                return FctOutcome(VERDICT_ERROR,
                                  f"channel '{step.channel}' not bound")
            ctx.log(f"tool command sent: {step.command}")
            # m119/F: gated like every other console send
            if not _wait_console_idle(channel, step, ctx):
                return FctOutcome(
                    VERDICT_ERROR,
                    "console busy: previous command still running", [])
            # M78-4: only output produced after this command may judge it
            _mark_channel(channel)
            _flush_channel(channel, ctx)
            channel.write(step.command)
            outcome = _capture_loop(channel, pass_kw, fail_kw,
                                    step.timeout_s or 30.0, ctx, [])
            if outcome.verdict != VERDICT_PASS:
                return outcome
        if step.params.get("confirm"):
            if ctx.human_confirm is None:
                return FctOutcome(VERDICT_ERROR, "no confirm hook bound")
            go = bool(ctx.human_confirm(step))
            ctx.log(f"human answer {'GO' if go else 'STOP'}")
            return FctOutcome(
                VERDICT_PASS if go else VERDICT_FAIL,
                "human GO" if go else "human STOP")
        return FctOutcome(VERDICT_FAIL, "no capture keywords and no "
                          "confirm configured")

    return FctOutcome(VERDICT_ERROR,
                      f"unknown category/type {step.category!r}/"
                      f"{step.type!r}")


def _resolve_deploy_local(ctx: FctContext, local: str) -> str:
    """Resolve a deploy local path: absolute as-is; otherwise next to
    the loaded plan (``plan_dir``), then the project folder under the
    projects workspace (``project_base``), then the CWD."""
    if os.path.isabs(local):
        return os.path.normpath(local)
    candidates = []
    if ctx.plan_dir:
        candidates.append(os.path.normpath(
            os.path.join(ctx.plan_dir, local)))
    if ctx.project_base:
        from ..gui.shell import resolve_tenant_base
        candidates.append(os.path.normpath(os.path.join(
            resolve_tenant_base(), ctx.project_base, local)))
    if not candidates:
        return os.path.normpath(local)
    for candidate in candidates:
        if os.path.exists(candidate):
            return candidate
    return candidates[0]


def _shell_quote_single(value: str) -> str:
    """POSIX single-quoted shell literal."""
    value = str(value if value is not None else "")
    return "'" + value.replace("'", "'\\''") + "'"


def _render_connect_wifi_script(text: str, run_vars: dict | None) -> str:
    """Apply the Equipment active AP profile to ``connect_wifi.sh`` text.

    The tracked project script keeps its safe template values; at deploy
    time the ACTIVE Router AP profile chosen on the Equipment page is the
    source of truth.  Only the two ROUTER declaration lines are rewritten
    (never the HOTSPOT pair), and credentials never appear on a command
    line, in logs or in the console echo.
    """
    values = dict(run_vars or {})
    ssid = str(values.get("router_ap_ssid") or "").strip()
    if not ssid:
        # No active Router AP configured -> leave the script untouched.
        return str(text or "")
    password = str(values.get("router_ap_password") or "")
    out = str(text or "")
    for key, value in (("ROUTER_SSID", ssid),
                       ("ROUTER_PASSWORD", password)):
        name = f"AP_PROFILE_{key}"
        pattern = re.compile(rf"(?m)^{re.escape(name)}=.*$")
        if not pattern.search(out):
            continue
        line = f"{name}={_shell_quote_single(value)}"
        out = pattern.sub(lambda _m, line=line: line, out, count=1)
    return out


def _materialize_connect_wifi_file(local: str, run_vars: dict | None
                                   ) -> tuple[str, str]:
    """Return ``(path_to_push, temp_dir)`` for a connect_wifi.sh deploy.

    A non-script / non-matching file is returned unchanged with an empty
    temp_dir.  Rewritten scripts live in a private temp directory whose
    lifecycle is owned by :func:`_run_serial_push` (removed right after
    the transfer, never persisted into the project or dist).
    """
    if not str(local or "").lower().endswith(".sh"):
        return local, ""
    try:
        with open(local, "r", encoding="utf-8", newline="") as handle:
            text = handle.read()
    except OSError:
        return local, ""
    if "AP_PROFILE_ROUTER_SSID=" not in text:
        return local, ""
    rendered = _render_connect_wifi_script(text, run_vars)
    if rendered == text:
        return local, ""
    import tempfile
    temp_dir = tempfile.mkdtemp(prefix="mtkgui_ap_")
    temp_path = os.path.join(temp_dir, os.path.basename(local))
    with open(temp_path, "w", encoding="utf-8", newline="") as handle:
        handle.write(rendered)
    return temp_path, temp_dir


def _run_serial_push(step: FctStep, ctx: FctContext, channel) -> FctOutcome:
    """Serial-console asset deployment (params.fct_serial_push):

    ``files`` is a list of {local, remote, optional unzip}; local paths
    are relative to the project folder.  A foreground progress dialog
    (when the GUI bound one) covers the transfer; every file is
    MD5-verified on the DUT.
    """
    from .serial_push import PushError, push_bundle

    if channel is None:
        return FctOutcome(VERDICT_ERROR,
                          "serial push: no console channel bound")
    spec = step.params.get("fct_serial_push") or {}
    files: list = []
    temp_dirs: list[str] = []
    total = 0
    missing: list = []
    for item in spec.get("files", []):
        local = _resolve_deploy_local(ctx, str(item.get("local", "")))
        if os.path.isfile(local):
            local, temp_dir = _materialize_connect_wifi_file(
                local, ctx.run_vars)
            if temp_dir:
                temp_dirs.append(temp_dir)
        entry = {"local": local, "remote": str(item.get("remote", ""))}
        if item.get("unzip"):
            entry["unzip"] = str(item["unzip"])
        files.append(entry)
        if os.path.isfile(local):
            total += os.path.getsize(local)
        else:
            missing.append(local)
    if not files:
        for temp_dir in temp_dirs:
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)
        return FctOutcome(VERDICT_ERROR, "serial push: no files configured")
    if missing:
        for temp_dir in temp_dirs:
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)
        return FctOutcome(VERDICT_ERROR,
                          "serial push: local file(s) missing: "
                          + "; ".join(missing))

    # overall progress across files (push_bundle reports per-file)
    state = {"offset": 0, "current": "", "size": 0}

    def _make_progress(stage):
        def progress(done, size, name):
            if name != state["current"]:
                if state["current"]:
                    state["offset"] += state["size"]
                state["current"], state["size"] = name, size
            overall = state["offset"] + done
            if stage is not None and total:
                pct = min(99, int(overall * 100 / total))
                stage(pct, f"Deploying {name} ({pct}%)")
        return progress

    try:
        budget_s = _step_budget(step)
        deadline = (time.monotonic() + budget_s) if budget_s > 0 else 0.0
        if ctx.progress_factory is not None:
            with ctx.progress_factory("Deploying test assets to DUT") as stage:
                results = push_bundle(
                    channel, files, log=ctx.log,
                    progress=_make_progress(stage), deadline=deadline)
        else:
            results = push_bundle(channel, files, log=ctx.log,
                                  deadline=deadline)
    except PushError as exc:
        return FctOutcome(VERDICT_FAIL, f"serial push: {exc}")
    except Exception as exc:                    # noqa: BLE001
        return FctOutcome(VERDICT_ERROR, f"serial push: {exc}")
    finally:
        if temp_dirs:
            import shutil
            for temp_dir in temp_dirs:
                shutil.rmtree(temp_dir, ignore_errors=True)

    deployed = ", ".join(os.path.basename(r["remote"]) for r in results)
    unzipped = [r for r in results if r.get("unzip")]
    detail = f"deployed {len(results)} file(s) [{deployed}]"
    if unzipped:
        detail += "; unzipped to " + ", ".join(r["unzip"] for r in unzipped)
    return FctOutcome(VERDICT_PASS, detail)


def _run_serial_transfer(step: FctStep, ctx: FctContext, channel) -> FctOutcome:
    """Serial Push/Pull (params.fct_serial_transfer, M46).

    The transfer runs over the console channel with the chunked base64
    + ACK protocol; an optional row baudrate is negotiated up front and
    BOTH ends are restored afterwards (a restore failure is a FAIL with
    an explicit message).  A local DIRECTORY is deployed file by file
    under ``<remote>/<dir basename>``.
    """
    from .serial_transfer import SerialTransferError, transfer

    if channel is None:
        return FctOutcome(VERDICT_ERROR,
                          "serial transfer: no console channel bound")
    spec = step.params.get("fct_serial_transfer") or {}
    direction = str(spec.get("direction") or "push").lower()
    local = str(spec.get("local") or "")
    if ctx.dut_report:
        local = local.replace("{{dut_report}}", ctx.dut_report)
    remote = str(spec.get("remote") or "").strip()
    baud = int(spec.get("baud") or 0)
    console_baud = int(spec.get("console_baud") or 115200)
    if not remote:
        return FctOutcome(VERDICT_ERROR,
                          "serial transfer: no DUT path configured")

    files: list = []            # (local_file, remote_file)
    if direction == "push":
        local = _resolve_deploy_local(ctx, local)
        if os.path.isdir(local):
            base_remote = remote.rstrip("/") or "/root"
            root_remote = f"{base_remote}/{os.path.basename(local.rstrip('/'))}"
            for root, _dirs, names in os.walk(local):
                rel = os.path.relpath(root, local)
                rel = "" if rel == "." else rel.replace(os.sep, "/")
                for name in sorted(names):
                    rpath = (f"{root_remote}/{rel}/{name}" if rel
                             else f"{root_remote}/{name}")
                    files.append((os.path.join(root, name), rpath))
        elif os.path.isfile(local):
            files.append((local, remote))
        else:
            return FctOutcome(VERDICT_FAIL,
                              f"serial push: local path not found: {local}")
    else:
        if not local:
            base = str(ctx.project_base or "")
            local = os.path.join(base, "outbox") if base else "outbox"
        local = _resolve_deploy_local(ctx, local)
        # W3-1: a pull lands in ONE file - a directory target is a
        # misconfigured row, so FAIL (Stop if failure aborts) instead of
        # the misleading Permission denied an open() would raise
        if os.path.isdir(local):
            return FctOutcome(
                VERDICT_FAIL,
                f"serial pull: the local target is a directory, not a file: "
                f"{local}")
        files.append((local, remote))
    if not files:
        return FctOutcome(VERDICT_FAIL,
                          "serial push: the local folder is empty")

    def _run(stage):
        def _progress(done, size, name):
            if stage is not None and size:
                pct = min(99, int(done * 100 / size))
                stage(pct, f"Transfer {name} ({pct}%)")
        try:
            for local_file, remote_file in files:
                if direction == "push":
                    parent = os.path.dirname(remote_file)
                    if parent:
                        channel.write(f"mkdir -p {parent}\n")
                transfer(channel, direction, local_file, remote_file,
                         baud=baud, console_baud=console_baud,
                         log=ctx.log, progress=_progress)
            return None
        except SerialTransferError as exc:
            return FctOutcome(VERDICT_FAIL, f"serial transfer: {exc}")
        except Exception as exc:                    # noqa: BLE001
            return FctOutcome(VERDICT_ERROR, f"serial transfer: {exc}")

    if ctx.progress_factory is not None:
        with ctx.progress_factory("Serial transfer") as stage:
            failed = _run(stage)
    else:
        failed = _run(None)
    if failed is not None:
        return failed
    if direction == "push":
        detail = f"pushed {len(files)} file(s) to {remote}"
    else:
        detail = f"pulled {remote} -> {files[0][0]}"
    return FctOutcome(VERDICT_PASS, detail)


class SftpTimeout(RuntimeError):
    """An SFTP transfer exceeded its configured timeout (M27 P10)."""


def _call_with_timeout(fn, timeout_s, *args):
    """Run ``fn(*args)`` on a daemon thread, bounded by ``timeout_s``.

    A ``timeout_s <= 0`` runs inline (wait forever, historic behaviour
    before the unified single-source timeout).  Returns the callable's
    result or raises :class:`SftpTimeout` when it did not finish."""
    timeout_s = float(timeout_s or 0.0)
    if timeout_s <= 0:
        return fn(*args)
    result: dict = {}

    def _work() -> None:
        try:
            result["value"] = fn(*args)
            result["ok"] = True
        except Exception as exc:          # noqa: BLE001 - re-raised
            result["exc"] = exc
            result["ok"] = False

    thread = threading.Thread(target=_work, daemon=True)
    thread.start()
    thread.join(timeout_s)
    if thread.is_alive():
        raise SftpTimeout(
            f"sftp transfer timed out after {timeout_s:.1f}s")
    if not result.get("ok"):
        raise result.get("exc")
    return result.get("value")


def _run_sftp(step: FctStep, ctx: FctContext, channel) -> FctOutcome:
    """sftp_put / sftp_get over an SSH channel exposing put_file /
    get_file (and remove_file for the post-fetch DUT cleanup).

    Behaviour is driven by the action registry args
    (``fct_build.action_args``): ``remove_remote_file`` and
    ``create_local_dir`` default to the historic True; ``timeout_s`` is
    the row's single-source timeout and bounds the transfer (M27 P10).
    A project can override any subset per step without touching the
    executor."""
    from ..gui.yamlbuild.fct_build import action_args
    p = step.params
    args = action_args(step)
    kind = str(p.get("kind") or p.get("action") or "")
    local = str(p.get("local") or "")
    remote = str(p.get("remote") or "")
    if ctx.dut_report:
        local = local.replace("{{dut_report}}", ctx.dut_report)
    local = os.path.normpath(local)   # one spelling on every platform
    timeout_s = float(args.get("timeout_s") or 0.0)
    try:
        if kind == "sftp_put":
            if not hasattr(channel, "put_file"):
                return FctOutcome(VERDICT_ERROR,
                                  "channel has no SFTP put_file")
            _call_with_timeout(channel.put_file, timeout_s, local, remote)
            return FctOutcome(VERDICT_PASS, f"put {local} -> {remote}")
        if kind == "sftp_get":
            if not hasattr(channel, "get_file"):
                return FctOutcome(VERDICT_ERROR,
                                  "channel has no SFTP get_file")
            if args.get("create_local_dir", True):
                parent = os.path.dirname(os.path.abspath(local))
                os.makedirs(parent, exist_ok=True)
            _call_with_timeout(channel.get_file, timeout_s, remote, local)
            # M80-F: remember what this run pulled; the report prefers the
            # newest fat.log over the console dump
            ctx.pulled_files.append(str(local))
            if args.get("remove_remote_file", True) \
                    and hasattr(channel, "remove_file"):
                try:
                    channel.remove_file(remote)
                except Exception as exc:              # noqa: BLE001
                    return FctOutcome(
                        VERDICT_PASS,
                        f"get {remote} -> {local}; DUT cleanup warn: {exc}")
                return FctOutcome(VERDICT_PASS,
                                  f"get {remote} -> {local}; "
                                  f"DUT file removed")
            return FctOutcome(VERDICT_PASS, f"get {remote} -> {local}")
        return FctOutcome(VERDICT_ERROR, f"unknown sftp kind {kind!r}")
    except SftpTimeout as exc:
        return FctOutcome(VERDICT_FAIL, f"sftp {kind} timeout: {exc}")
    except Exception as exc:                            # noqa: BLE001
        return FctOutcome(VERDICT_FAIL, f"sftp error: {exc}")


def attempt_retry(step: FctStep, ctx: FctContext) -> bool:
    """Retry bookkeeping hook (log point); the loop lives in
    execute_fct_step — this documents the record point only."""
    return False


def make_virtual_context(scripted: dict | None = None,
                         human_answers: list | None = None,
                         station: str = "STATION-A",
                         user: str = "op") -> tuple:
    """Convenience for Virtual/tests: (context, channels) — a virtual
    channel per requested key with injectable output.  The context
    keyword tables start EMPTY: tests set exactly the keywords the
    step under test declares (no default-table cross-talk)."""
    channels = {key: VirtualFctChannel() for key in (scripted or {})}
    answers = list(human_answers or [])

    def confirm(step) -> bool:
        return answers.pop(0) if answers else True

    def sink(message: str) -> None:
        pass                                    # tests assert via outcome

    ctx = FctContext(channels=channels, station_id=station, user=user,
                     log_sink=sink, human_confirm=confirm)
    for key, lines in (scripted or {}).items():
        channels[key].inject_output(lines)
    return ctx, channels
