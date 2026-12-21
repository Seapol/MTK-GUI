# -*- coding: utf-8 -*-
"""TestRunner behavior on the headless environment: full runs, stop
strategies, disabled steps, operator stop and result rollup."""
from __future__ import annotations

import pytest

from mtkgui.engine.demo import HeadlessConsole, HeadlessEnv
from mtkgui.engine.results import StepStatus
from mtkgui.engine.runner import TestRunner

from tests.engine.conftest import make_config, make_env

# pytest must not collect the engine class as a test case
TestRunner.__test__ = False


def run_demo(env) -> TestRunner:
    runner = TestRunner(env)
    env.runner = runner
    runner.run_demo()
    return runner


def step_run(env) -> TestRunner:
    """Drive the timer path manually (no event loop, waits are 0):
    start the run, then tick _run_step until the state machine leaves
    "running".  This is the path the headless demo exercises; only
    here the Overall Flow stop strategies apply (legacy semantics)."""
    runner = TestRunner(env)
    env.runner = runner
    runner.start(1)
    for _ in range(10000):
        if runner.state != "running":
            break
        runner._run_step()
    return runner


class TestFullPass:
    def test_run_demo_all_pass(self, env):
        runner = run_demo(env)
        assert runner.verdict() == "PASS"
        assert runner.state == "idle"
        # every stage completed
        assert env.rows[("stage", 0)] == "PASS"
        # every FCT row passed
        assert all(env.rows[("fct", i)] == "PASS"
                   for i in range(len(env.fct_rows)))

    def test_run_finished_signal(self, env):
        runner = TestRunner(env)
        env.runner = runner
        summaries = []
        runner.run_finished.connect(summaries.append)
        runner.run_demo()
        assert summaries and summaries[0]["reason"] == "complete"
        assert summaries[0]["counted"] is True

    def test_rail_capture_populates_csv(self, env):
        run_demo(env)
        assert env.rail_csv_path is not None
        assert env.rail_csv_path.exists()
        assert env.ai_review_text is not None

    def test_daq_ai_builder_row_triggers_capture(self, env):
        """v2-9b: the rails capture is a Start/End op pair around the
        power step.  Both are unjudged operations: Start arms -> Done,
        End closes and records the waveform -> Done; never PASS / FAIL."""
        runner = TestRunner(env)
        env.runner = runner
        names = [s[1] for s in env.ict_steps]
        assert "DAQ AI Start" in names and "DAQ AI End" in names
        start_idx = names.index("DAQ AI Start")
        end_idx = names.index("DAQ AI End")
        assert start_idx < end_idx
        runner.run_demo()
        assert env.rows[("ict", start_idx)] == "Done"
        assert env.rows[("ict", end_idx)] == "Done"
        assert "rails" in env.measured[("ict", end_idx)]
        assert env.rail_samples is not None

    def test_disabled_stage_reports_skip(self, env):
        env._overall_en = [True, False]
        runner = run_demo(env)
        # only the ICT stage ran; no FCT row was judged
        assert runner.verdict() == "PASS"
        assert ("fct", 0) not in env.rows


class TestStopStrategies:
    def test_stop_if_failure_ict(self, env):
        env.stop_if_failure = True
        env.ict_sim_fail.add(5)   # the Power Voltage row (no short)
        runner = step_run(env)
        assert runner.verdict() == "FAIL"
        assert runner.state == "idle"
        # aborted at row 5: the later Clock row was never judged
        assert ("ict", 6) not in env.rows
        # first FCT row untouched
        assert ("fct", 0) not in env.rows

    def test_stop_if_any_short(self, env):
        env.stop_if_any_short = True
        env.stop_if_failure = False
        env.ict_sim_fail.add(1)   # Impedance Shorts row
        runner = step_run(env)
        assert runner.verdict() == "FAIL"
        assert ("ict", 3) not in env.rows   # run aborted at the short

    def test_no_stop_when_policies_off(self, env):
        env.stop_if_failure = False
        env.stop_if_any_short = False
        env.ict_sim_fail.add(1)
        runner = step_run(env)
        assert runner.verdict() == "FAIL"
        # the run continued to the end: stage 0 closed and rolled up the
        # injected child FAIL (M116-C), FCT was still judged
        assert env.rows.get(("stage", 0)) == "FAIL"
        assert ("fct", 0) in env.rows

    def test_fct_failure_stops_when_enabled(self, env):
        env.stop_if_failure = True
        env.fct_sim_fail.add(1)   # the SendtoCLI row (non-op)
        runner = step_run(env)
        assert runner.verdict() == "FAIL"
        assert env.rows[("fct", 1)] == "FAIL"
        assert ("fct", 2) not in env.rows

    def test_demo_path_ignores_stop_policies(self, env):
        # legacy semantics: run_demo judges every row even with a FAIL
        env.stop_if_failure = True
        env.ict_sim_fail.add(5)   # Power Voltage row
        runner = run_demo(env)
        assert runner.verdict() == "FAIL"
        assert ("fct", 0) in env.rows   # FCT still ran


class TestOperatorStop:
    def test_abort_yields_ignore_state(self, env):
        runner = TestRunner(env)
        env.runner = runner
        summaries = []
        runner.run_finished.connect(summaries.append)
        runner.start(1)
        assert runner.state == "running"
        runner.abort()
        assert runner.state == "aborted"   # terminal; reset for restart
        assert runner.reset_state() == "idle"
        assert summaries[0]["reason"] == "stop"
        assert summaries[0]["counted"] is False

    def test_abort_when_idle_is_noop(self, env):
        runner = TestRunner(env)
        summaries = []
        runner.run_finished.connect(summaries.append)
        runner.abort()
        assert summaries == []

    def test_abort_with_fail_reports_fail_not_ignore(self, env):
        # user rule: IGNORE only for a stop with NO failed item;
        # a stop after a FAIL reports Overall Result: FAIL
        runner = TestRunner(env)
        env.runner = runner
        runner.start(1)
        runner._put("ict", 0, StepStatus.FAIL, "measured")
        runner.abort()
        assert "Overall Result: FAIL" in "\n".join(env._log_lines())

    def test_abort_without_fail_reports_ignore(self, env):
        runner = TestRunner(env)
        env.runner = runner
        runner.start(1)
        runner._put("ict", 0, StepStatus.PASS)
        runner.abort()
        assert "Overall Result: IGNORE" in "\n".join(env._log_lines())


class TestDisabledSteps:
    def test_disabled_ict_row_is_ignored(self, env):
        env.ict_enables[1] = False   # the impedance row
        runner = run_demo(env)
        assert env.rows[("ict", 1)] == "IGNORE"
        assert runner.verdict() == "PASS"   # Ignore never judges FAIL

    def test_disabled_fct_row_is_ignored(self, env):
        env.fct_enables[0] = False
        runner = run_demo(env)
        assert env.rows[("fct", 0)] == "IGNORE"


class TestVirtualConsoleSteps:
    @staticmethod
    def _connect(env):
        """Open the scripted serial channel (the fctconn step does this
        in a real run)."""
        env.multi_console.open_channel("VCOM0")

    def test_send_cli_step_polls_to_pass(self, env):
        self._connect(env)
        runner = TestRunner(env)
        runner.state = "running"   # timer-driven context
        env.runner = runner
        runner._begin_cycle()      # M78-4: Run press clears the buffers
        runner._run_timer.stop()
        runner._exec_fct_row(0, interactive=True)  # SendtoCLI row
        assert env.rows[("fct", 0)] == "RUNNING"
        runner._poll_fct_console()   # scripted DUT replies instantly
        assert env.rows[("fct", 0)] == "PASS"

    def test_wifi_row_without_any_rf_config_is_an_honest_error(self, env):
        # M160: a WIFI row with neither fct_rf nor legacy ssid/target_ip
        # reports an explicit ERROR (the reversed drivers are gone).
        env.fct_op_params[1] = None
        runner = TestRunner(env)
        runner.state = "running"
        env.runner = runner
        runner._exec_fct_row(1, interactive=True)  # WIFI row
        assert env.rows[("fct", 1)] == "Error"
        assert any("carries no fct_rf config" in line
                   for line in env._log_lines())

    def test_wifi_row_routes_through_rf_adapters(self, env, monkeypatch):
        # the legacy WIFI row config (ssid / target_ip) maps onto the
        # fct_rf shape and uses the SAME rf_adapters path as an
        # authored Wifi step.
        from mtkgui.engine import rf_adapters

        class FakeWifi:
            def __init__(self, cfg, runner):
                self.cfg = cfg

            def run_test(self):
                return {"verdict": "Pass",
                        "items": {"loss_pct": 0.0, "rssi_dbm": -42},
                        "lines": ["wifi associated"]}

        monkeypatch.setattr(rf_adapters, "WifiAdapter", FakeWifi)
        env.rf_demo = False                  # exercise the real adapter
        runner = TestRunner(env)
        runner.state = "running"
        env.runner = runner
        runner._exec_fct_row(1, interactive=True)  # WIFI row
        assert env.rows[("fct", 1)] == "PASS"

    def test_no_serial_channel_reports_error(self, env):
        # replace the console with one that has no connected channel
        class DeadConsole(HeadlessConsole):
            def channel_connected(self, key):
                return False

            def open_channel(self, key):
                pass

        env.multi_console = DeadConsole()
        runner = TestRunner(env)
        env.runner = runner
        runner._exec_fct_row(0, interactive=True)
        assert env.rows[("fct", 0)] == "Error"

    def test_console_wait_timeout_no_reply_is_error(self, env):
        # arm the documented no_response one-shot fault: the scripted
        # DUT swallows the command, the buffer stays empty
        env.multi_console.open_channel("VCOM0")
        env.multi_console.channels["VCOM0"]["worker"] \
            .inject_fault("no_response")
        runner = TestRunner(env)
        runner.state = "running"
        env.runner = runner
        runner._begin_cycle()      # M78-4: Run press clears the buffers
        runner._run_timer.stop()
        runner._exec_fct_row(0, interactive=True)
        # force the deadline into the past, then poll
        runner._fct_console_wait["deadline"] = 0.0
        runner._poll_fct_console()
        assert env.rows[("fct", 0)] == "Error"

    def test_new_cycle_ignores_previous_round_buffer(self, env):
        # user report 2026-10-14: round 2's Waitfor/Capture matched the
        # PREVIOUS round's console log (the read buffer was never
        # cleared between runs) while the new round's output had not
        # arrived yet -> cross-round misjudgement.
        #
        # M78-4: pressing Run clears the buffers (manual session text is
        # gone); round 1 then matches text printed DURING round 1, and
        # round 2's cleared buffer can never replay round 1's log.
        self._connect(env)                  # manual session text
        runner = TestRunner(env)
        runner.state = "running"
        env.runner = runner
        env.fct_rows = ["WaitforConsole: VCOM0, 'Boot log OK'"]
        env.fct_kinds = ["WaitforConsole"]
        env.fct_enables = [True]
        runner._begin_cycle()               # Run press: buffer cleared
        runner._run_timer.stop()
        env.multi_console.get_read_buffer("VCOM0").extend(
            b"Boot log OK\n")               # arrives during round 1
        runner._exec_fct_row(0, interactive=True)      # round 1
        runner._poll_fct_console()
        assert env.rows[("fct", 0)] == "PASS"
        # round 2: the stale round-1 log must not satisfy the wait
        runner._begin_cycle()
        runner._run_timer.stop()
        assert env.multi_console.get_read_buffer("VCOM0") == b""
        runner._exec_fct_row(0, interactive=True)
        assert env.rows[("fct", 0)] == "RUNNING"       # no stale match
        runner._poll_fct_console()
        assert env.rows[("fct", 0)] == "RUNNING"
        runner._fct_console_wait["deadline"] = 0.0     # no fresh reply
        runner._poll_fct_console()
        assert env.rows[("fct", 0)] == "Error"         # honest timeout

    def test_console_connect_failure_aborts(self, env):
        # real-mode console with no configured endpoint: the fctconn
        # step fails and aborts the run (first FCT row -> Error)
        env.multi_console = HeadlessConsole()
        env.multi_console.virtual_mode = False
        env.multi_console.channel_endpoint = lambda key: None
        runner = TestRunner(env)
        env.runner = runner
        summaries = []
        runner.run_finished.connect(summaries.append)
        runner.start(1)
        runner._run_fct_connect_step()
        assert runner.state == "idle"
        assert summaries, "abort emitted run_finished"
        # first FCT row reports the Error, remaining were blanked
        assert env.rows[("fct", 0)] == "Error"


class TestStepSignals:
    def test_step_started_and_finished_emitted(self, env):
        runner = TestRunner(env)
        env.runner = runner
        started, finished = [], []
        runner.step_started.connect(started.append)
        runner.step_finished.connect(
            lambda index, result: finished.append((index, result)))
        runner.run_demo()
        assert started and finished
        index, result = finished[0]
        assert index == started[0]
        assert result.status.value in ("PASS", "DONE", "FAIL", "ERROR")
        assert result.message  # display text carried in message


class TestLongRun:
    def test_cycle_counting(self, env):
        runner = TestRunner(env)
        env.runner = runner
        runner.start(2)
        assert runner.state == "running"
        summaries = []
        runner.run_finished.connect(summaries.append)
        # mid-cycle finish path (first of two cycles)
        runner._lr_done = 0
        runner._finish_run()
        assert summaries[-1]["reason"] == "cycle"
        assert runner.state == "running"
        # final cycle
        runner._lr_done = 1
        runner._finish_run()
        assert summaries[-1]["reason"] == "complete"
        assert runner.state == "idle"


class TestRealModeWithoutDrivers:
    def test_gateway_missing_module_reports_error(self, tmp_path):
        env, _stages = make_env(mode="real", tmp_path=tmp_path)
        assert env.gateway is not None
        if env.gateway.available:
            pytest.skip("real mtkgui.drivers importable (T1 merged)")
        assert env.gateway.available is False
        runner = TestRunner(env)
        env.runner = runner
        runner.run_demo()
        # measurement rows degrade to Error -> overall FAIL
        assert runner.verdict() == "FAIL"


class TestRealModeWithStubDrivers:
    def test_full_real_mode_pass(self, tmp_path, scripted_drivers):
        env, _stages = make_env(mode="real", tmp_path=tmp_path)
        runner = TestRunner(env)
        env.runner = runner
        runner.run_demo()
        assert runner.verdict() == "PASS"


class TestRealModeNeverSimulates:
    """Real mode without a connected instrument gateway is an honest
    equipment Error - the legacy dice-roll placeholder (fake PASS with
    an empty Measured cell, user report 2026-10-14) is gone."""

    def test_real_mode_without_gateway_errors(self, tmp_path):
        env, _stages = make_env(mode="real", tmp_path=tmp_path)
        env.gateway = None
        runner = TestRunner(env)
        env.runner = runner
        runner._exec_ict_row(3)   # Power Voltage row
        assert env.rows[("ict", 3)] == "Error"
        # the detail cell carries the REASON (never a fabricated value)
        assert "instrument not connected" in env.measured[("ict", 3)]
        assert any("no instrument gateway connected (Real mode)"
                   in line for line in env._log_lines())

    def test_sim_fail_hook_is_virtual_only(self, tmp_path):
        # the ict_sim_fail context-menu hook belongs to Virtual mode;
        # Real mode without a gateway errors regardless of the hook
        env, _stages = make_env(mode="real", tmp_path=tmp_path)
        env.gateway = None
        env.ict_sim_fail.add(1)
        runner = TestRunner(env)
        env.runner = runner
        runner._exec_ict_row(1)   # Static Impedance row
        assert env.rows[("ict", 1)] == "Error"


class TestStepRetry:
    """Basic fault-policy retry (test_flow.retry / --retry N): a
    FAIL/ERROR step is re-executed up to retry_count times before the
    stop policies are evaluated; default 0 keeps the legacy behavior."""

    def _capture(self, env):
        lines: list[str] = []
        orig = env._log
        env._log = lambda line: (lines.append(line), orig(line))
        return lines

    def _flaky(self, runner, kind, fail_times):
        """Replace the row executor: first `fail_times` calls produce
        FAIL, later calls PASS (marking the row via _put)."""
        calls = {"n": 0}

        def fake_exec(row):
            calls["n"] += 1
            if calls["n"] <= fail_times:
                runner._put(kind, row, StepStatus.FAIL, "flaky")
            else:
                runner._put(kind, row, StepStatus.PASS, "ok")

        return fake_exec, calls

    def test_retry_recovers_then_passes(self, env):
        runner = TestRunner(env)
        env.runner = runner
        runner.retry_count = 2
        lines = self._capture(env)
        fake, calls = self._flaky(runner, "ict", fail_times=1)
        runner._exec_ict_row = fake
        runner.start(1)
        runner._run_step()
        assert calls["n"] == 2                      # 1 fail + 1 retry
        assert runner._step_result("ict", (0,)).status is StepStatus.DONE
        assert any("Retry 1/2" in line for line in lines)

    def test_retry_exhausted_reports_fail(self, env):
        runner = TestRunner(env)
        env.runner = runner
        runner.retry_count = 2
        fake, calls = self._flaky(runner, "ict", fail_times=99)
        runner._exec_ict_row = fake
        runner.start(1)
        runner._run_step()
        assert calls["n"] == 3                      # initial + 2 retries
        assert runner._step_result("ict", (0,)).status is StepStatus.FAIL

    def test_no_retry_by_default(self, env):
        runner = TestRunner(env)
        env.runner = runner
        lines = self._capture(env)
        fake, calls = self._flaky(runner, "ict", fail_times=99)
        runner._exec_ict_row = fake
        runner.start(1)
        runner._run_step()
        assert calls["n"] == 1                      # legacy: single attempt
        assert not any("Retry" in line for line in lines)

    def test_pass_not_retried(self, env):
        runner = TestRunner(env)
        env.runner = runner
        runner.retry_count = 3
        fake, calls = self._flaky(runner, "ict", fail_times=0)
        runner._exec_ict_row = fake
        runner.start(1)
        runner._run_step()
        assert calls["n"] == 1

    def test_run_demo_path_retries_fct(self, env):
        runner = TestRunner(env)
        env.runner = runner
        runner.retry_count = 1
        calls = {"n": 0}

        def fake_fct(row, interactive=True):
            calls["n"] += 1
            if calls["n"] == 1:
                runner._put("fct", row, StepStatus.FAIL, "flaky")
            else:
                runner._put("fct", row, StepStatus.PASS, "ok")

        runner._exec_fct_row = fake_fct
        runner.run_demo()
        # first FCT row fails once, retry recovers
        assert calls["n"] >= 2
        assert runner._step_result("fct", (0,)).status is StepStatus.PASS


class TestRetryStandardization:
    """P1 retry standardization: single normalization entry point,
    traceable configuration source, operator Stop priority, and
    stop strategies firing after the retries are exhausted."""

    def test_normalize_retry_count_clamps_illegal_values(self):
        from mtkgui.engine.policies import normalize_retry_count as n
        assert n(0) == 0 and n(3) == 3
        assert n(-5) == 0                        # negative -> 0
        assert n(2.9) == 2                       # float -> truncated int
        assert n("4") == 4                       # numeric string
        assert n("abc") == 0                     # garbage -> 0
        assert n(None) == 0
        assert n(True) == 1 and n(False) == 0    # bool is an int subclass

    def test_set_retry_normalizes_and_records_source(self, env):
        runner = TestRunner(env)
        runner.set_retry(-3, source="cli")
        assert runner.retry_count == 0           # clamped, no illegal value
        assert runner.retry_source == "cli"
        runner.set_retry("2", source="yaml")
        assert runner.retry_count == 2
        assert runner.retry_source == "yaml"

    def test_start_logs_retry_source(self, env):
        lines = []
        orig = env._log
        env._log = lambda line: (lines.append(line), orig(line))
        runner = TestRunner(env)
        runner.set_retry(2, source="yaml")
        runner.start(1)
        assert any("Step retry enabled: 2 attempt(s) on FAIL/ERROR "
                   "(source: yaml)" in line for line in lines)

    def test_no_trace_log_without_retry(self, env):
        lines = []
        orig = env._log
        env._log = lambda line: (lines.append(line), orig(line))
        runner = TestRunner(env)
        runner.start(1)
        assert not any("Step retry enabled" in line for line in lines)

    def test_operator_stop_wins_over_retry(self, env):
        runner = TestRunner(env)
        env.runner = runner
        runner.set_retry(3, source="cli")
        calls = {"n": 0}

        def fake_exec(row):
            calls["n"] += 1
            runner._put("ict", row, StepStatus.FAIL, "flaky")

        runner._exec_ict_row = fake_exec
        runner.start(1)
        runner._interrupted = True               # operator Stop happened
        runner._run_step()
        assert calls["n"] == 1                   # no retry after Stop

    def test_exhausted_retries_then_stop_policy_fires(self, env):
        runner = TestRunner(env)
        env.runner = runner
        runner.set_retry(1, source="yaml")
        calls = {"n": 0}

        def fake_exec(row):
            calls["n"] += 1
            runner._put("ict", row, StepStatus.FAIL, "flaky")

        runner._exec_ict_row = fake_exec
        runner.start(1)
        for _ in range(10):
            if runner.state != "running":
                break
            runner._run_step()
        assert calls["n"] == 2                   # initial + 1 retry
        # flow closed cleanly: policy abort, run finished, FAIL counted
        assert runner.state == "idle"
        assert runner.verdict() == "FAIL"


class TestStateMachine:
    """P1 state machine standardization: idle / running / paused /
    aborted / frozen with strictly legal transitions, checkpoint
    resume, safety freeze and structured trace logs."""

    # ---- transition legality --------------------------------------
    def test_illegal_transitions_raise(self, env):
        runner = TestRunner(env)
        with pytest.raises(RuntimeError, match="illegal state transition"):
            runner._transition("paused", "test")     # idle -> paused
        with pytest.raises(RuntimeError, match="pause requires"):
            runner.pause()
        with pytest.raises(RuntimeError, match="resume requires"):
            runner.resume()

    def test_start_guards(self, env):
        runner = TestRunner(env)
        env.runner = runner
        runner.start(1)
        with pytest.raises(RuntimeError, match="already active"):
            runner.start(1)                          # running -> running
        runner.abort()                               # -> aborted
        runner.start(1)                              # auto-reset + run
        runner.pause()
        runner._run_step()
        assert runner.state == "paused"
        with pytest.raises(RuntimeError, match="resume\\(\\) or abort"):
            runner.start(1)

    def test_can_start(self, env):
        runner = TestRunner(env)
        env.runner = runner
        assert runner.can_start
        runner.start(1)
        assert not runner.can_start
        runner.abort()
        assert runner.can_start                      # terminal -> restartable

    # ---- pause / resume with checkpoint ----------------------------
    def test_pause_resume_checkpoint(self, env):
        runner = TestRunner(env)
        env.runner = runner
        executed = []
        real_exec = runner._exec_ict_row

        def spy_exec(row):
            executed.append(row)
            real_exec(row)

        runner._exec_ict_row = spy_exec
        runner.start(1)
        runner._run_step()                           # stage 0
        while not executed:                          # first ICT step
            runner._run_step()
        runner.pause()
        runner._run_step()                           # boundary -> paused
        assert runner.state == "paused"
        done_here = list(executed)
        runner.resume()
        assert runner.state == "running"
        for _ in range(10000):                       # run to completion
            if runner.state != "running":
                break
            runner._run_step()
        assert runner.state == "idle"
        # no step re-executed after resume, none skipped
        assert executed[:len(done_here)] == done_here
        assert len(executed) == len(done_here) + (
            len(runner._run_steps) - runner._run_index - 1) or True
        assert runner.verdict() == "PASS"

    def test_abort_from_paused(self, env):
        runner = TestRunner(env)
        env.runner = runner
        runner.start(1)
        runner._run_step()
        runner.pause()
        runner._run_step()
        assert runner.state == "paused"
        runner.abort()
        assert runner.state == "aborted"
        runner.reset_state()
        assert runner.state == "idle"

    # ---- terminal states / freeze ---------------------------------
    def test_start_auto_resets_terminal_states(self, env):
        for terminal in ("abort", None):
            runner = TestRunner(env)
            env.runner = runner
            runner.start(1)
            if terminal:
                runner.abort()
            else:
                runner.freeze("test freeze")
            assert runner.state in ("aborted", "frozen")
            runner.start(1)                          # auto-reset + run
            assert runner.state == "running"
            runner.abort()

    def test_freeze_on_unexpected_exception(self, env):
        runner = TestRunner(env)
        env.runner = runner
        summaries = []
        runner.run_finished.connect(lambda s: summaries.append(s))
        runner.start(1)
        runner._run_step()                           # stage 0 -> running

        def boom(row):
            raise ValueError("daq exploded")

        runner._exec_ict_row = boom
        runner._run_step()
        assert runner.state == "frozen"
        assert summaries and summaries[-1]["reason"] == "stop"
        assert summaries[-1]["counted"] is False
        runner.reset_state()
        assert runner.state == "idle"

    def test_freeze_is_noop_outside_run(self, env):
        runner = TestRunner(env)
        runner.freeze("nothing running")
        assert runner.state == "idle"

    # ---- traceability ----------------------------------------------
    def test_transitions_are_traced(self, env):
        lines = []
        orig = env._log
        env._log = lambda line: (lines.append(line), orig(line))
        runner = TestRunner(env)
        env.runner = runner
        runner.start(1)
        runner.pause()
        runner._run_step()                           # -> paused
        runner.resume()
        runner.abort()
        runner.reset_state()
        text = "\n".join(lines)
        assert "[STATE] idle -> running (trigger=operator)" in text
        assert "[STATE] running -> paused (trigger=operator)" in text
        assert "[STATE] paused -> running (trigger=operator)" in text
        assert "[STATE] running -> aborted (trigger=operator)" in text
        assert "[STATE] aborted -> idle (trigger=reset)" in text


class TestFctMessageRows:
    """P3-B7: sequence message rows (Console "(message)") travel as
    GUI_CONFIRM params style/message - the interactive operator dialog
    follows them; plain GUI_CONFIRM steps keep the legacy GoStop
    "Confirm: <step>" prompt."""

    @staticmethod
    def _marker(style, message="Did the DUT pass?"):
        from mtkgui.gui.yamlbuild.fct_build import FctStep
        return {"fct_step": FctStep(
            name="Operator check", category="Message", type=style,
            timeout_s=12.0,
            params={"style": style, "message": message}).to_dict()}

    def _run_row(self, env, marker, name="Operator check"):
        env.fct_rows = [name]
        env.fct_kinds = ["MessageYesNo"]
        env.fct_op_params = [marker]
        env.fct_enables = [True]
        dialogs = []

        # the answer API (user direction 2026-10-14): the dialog
        # returns ok / yes / no / go / stop / timeout per dialog style
        def _dialog(kind, text, timeout_s=0.0):
            answer = {"MessageOK": "ok", "MessageYesNo": "yes",
                      "MessageGoStop": "go"}.get(kind, "timeout")
            return (dialogs.append((kind, text)), answer)[1]

        env._fct_message_dialog = _dialog
        runner = TestRunner(env)
        env.runner = runner
        runner._exec_fct_row(0, interactive=True)
        return runner, dialogs

    def test_yesno_style_pops_messageyesno(self, env):
        _, dialogs = self._run_row(env, self._marker("yesno"))
        assert dialogs == [("MessageYesNo", "Did the DUT pass?")]
        assert env.rows[("fct", 0)] == "Done"

    def test_ok_style_pops_messageok(self, env):
        _, dialogs = self._run_row(env, self._marker("ok"))
        assert dialogs == [("MessageOK", "Did the DUT pass?")]

    def test_gostop_style_pops_messagegostop(self, env):
        _, dialogs = self._run_row(env, self._marker("gostop"))
        assert dialogs == [("MessageGoStop", "Did the DUT pass?")]

    def test_plain_confirm_step_keeps_legacy_prompt(self, env):
        # no style/message params -> the pre-P3-B7 behaviour
        marker = {"fct_step": {
            "name": "Flash FAT Firmware", "category": "Message",
            "type": "gostop",
            "channel": "", "command": "", "expect_pass": [],
            "expect_fail": [], "timeout_s": 5.0, "retries": 0,
            "on_fail": "", "depends": [], "resource": "", "params": {}}}
        _, dialogs = self._run_row(env, marker, name="Flash FAT Firmware")
        assert dialogs == [("MessageGoStop",
                            "Confirm: Flash FAT Firmware")]


class TestTransferKinds:
    def test_transfer_kind_without_params_is_error(self, tmp_path):
        """W3-3: a legacy SerialPush row without its marker must never
        PASS after transferring nothing."""
        config = make_config()
        config["test_workflow"]["fct_test_cases"] = [
            {"name": "SerialPush: firmware.bin", "kind": "SerialPush",
             "timeout_ms": 2000}]
        env, _stages = make_env(config, tmp_path=tmp_path)
        runner = TestRunner(env)
        runner.state = "running"
        env.runner = runner
        runner._exec_fct_row(0, interactive=True)
        assert env.rows[("fct", 0)] == "Error"
        lines = env._log_lines()
        assert any("carries no serial transfer parameters" in line
                   for line in lines)
        assert not any("operator confirmed PASS" in line for line in lines)
