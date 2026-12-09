# -*- coding: utf-8 -*-
"""Shared Firmware Flash executor (node 03 Test + node 06 FCT run).

One implementation for both callers:

* CLI: run the command on the HOST PC in ``cli.working_dir``; the output
  is captured line by line.  PASS = the Pass keyword appears; FAIL =
  a Fail keyword appears or the Pass keyword never appears.
* GUI: only verify that the third-party GUI can start.  A running
  instance is never killed by MTK; the caller decides whether to reuse
  it or wait for the operator to close it.
* Go / Stop: an optional callback shows the operator message.  This is
  part of the flash item, not a separate step.

The runner never hides a failure: the returned mapping carries the
verdict, reason, full output (stdout + stderr) and a timestamp.
"""
from __future__ import annotations

import os
import time
from datetime import datetime

VERDICT_PASS = "PASS"
VERDICT_FAIL = "FAIL"
VERDICT_ERROR = "ERROR"


def _keyword_list(value) -> list[str]:
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    return [str(item).strip() for item in (value or []) if str(item).strip()]


def _match(text: str, keywords: list[str]) -> str:
    low = text.lower()
    for keyword in keywords:
        if keyword and keyword.lower() in low:
            return keyword
    return ""


def run_cli_item(item: dict, *, confirm=None, log_sink=None,
                 timeout_s: float = 60.0,
                 require_exit_zero: bool = False) -> dict:
    """Run one CLI flash item on the host PC and judge its output."""
    from .host_cli import HostCliRunner

    cli = dict(item.get("cli") or {})
    command = str(cli.get("command") or "").strip()
    cwd = str(cli.get("working_dir") or "").strip()
    if not command:
        return {"verdict": VERDICT_ERROR, "reason": "CLI command is empty",
                "command": command, "working_dir": cwd, "lines": [],
                "stdout": "", "stderr": "", "exit_code": None,
                "matched_keyword": "", "duration_s": 0.0,
                "timestamp": datetime.now().isoformat(timespec="seconds")}
    if not cwd:
        return {"verdict": VERDICT_ERROR,
                "reason": "CLI working directory is empty",
                "command": command, "working_dir": cwd, "lines": [],
                "stdout": "", "stderr": "", "exit_code": None,
                "matched_keyword": "", "duration_s": 0.0,
                "timestamp": datetime.now().isoformat(timespec="seconds")}
    pass_keywords = _keyword_list(cli.get("pass_keywords"))
    fail_keywords = _keyword_list(cli.get("fail_keywords"))
    message = str(item.get("operator_message") or "").strip()
    if message:
        if confirm is None:
            return {"verdict": VERDICT_FAIL,
                    "reason": "Go/Stop confirm hook is not bound",
                    "command": command, "working_dir": cwd, "lines": [],
                    "stdout": "", "stderr": "", "exit_code": None,
                    "matched_keyword": "", "duration_s": 0.0,
                    "timestamp": datetime.now().isoformat(timespec="seconds")}
        if not bool(confirm(item)):
            return {"verdict": VERDICT_FAIL, "reason": "human STOP",
                    "command": command, "working_dir": cwd, "lines": [],
                    "stdout": "", "stderr": "", "exit_code": None,
                    "matched_keyword": "", "duration_s": 0.0,
                    "timestamp": datetime.now().isoformat(timespec="seconds")}
    runner = HostCliRunner(log_sink=log_sink)
    started = time.monotonic()
    result = runner.run(command,
                        timeout_s=max(float(timeout_s or 60.0), 0.1),
                        cwd=cwd, require_exit_zero=require_exit_zero,
                        idle_timeout=True)
    elapsed = time.monotonic() - started
    # HostCliRunner returns the two streams separately through a private
    # attribute set by its caller; this executor keeps its own split.
    stdout = "\n".join(result.lines)
    stderr = ""
    text = stdout
    if str(result.reason or "").startswith(("CLI idle timeout",
                                            "timeout after")):
        return {
            "verdict": VERDICT_FAIL,
            "reason": result.reason,
            "command": command,
            "working_dir": cwd,
            "lines": list(result.lines),
            "stdout": stdout,
            "stderr": stderr,
            "exit_code": result.exit_code,
            "matched_keyword": "",
            "duration_s": round(elapsed, 3),
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        }
    fail_hit = _match(text, fail_keywords)
    pass_hit = _match(text, pass_keywords)
    if fail_hit:
        verdict, reason = VERDICT_FAIL, f"fail keyword '{fail_hit}'"
    elif pass_hit:
        verdict, reason = VERDICT_PASS, f"pass keyword '{pass_hit}'"
    elif require_exit_zero and result.exit_code == 0:
        verdict, reason = VERDICT_PASS, "exit code 0 (no keyword)"
    else:
        verdict, reason = VERDICT_FAIL, "pass keyword not found"
    return {
        "verdict": verdict,
        "reason": reason,
        "command": command,
        "working_dir": cwd,
        "lines": list(result.lines),
        "stdout": stdout,
        "stderr": stderr,
        "exit_code": result.exit_code,
        "matched_keyword": pass_hit or fail_hit,
        "duration_s": round(elapsed, 3),
        "timestamp": datetime.now().isoformat(timespec="seconds"),
    }


def gui_process_running(path: str) -> bool:
    """Best-effort check whether the third-party GUI is already open."""
    from .fct_test_runner import _flash_gui_process_running
    return bool(_flash_gui_process_running(str(path or "")))


def wait_for_gui_exit(path: str, timeout_s: float | None = None,
                      poll_s: float = 0.5) -> bool:
    """Wait until the operator closes the process.

    ``timeout_s`` is retained only for callers that explicitly need a
    bound; the Firmware Flash GUI path passes ``None`` and waits forever.
    """
    deadline = (None if timeout_s is None
                else time.monotonic() + max(float(timeout_s or 0.0), 0.1))
    while True:
        if not gui_process_running(path):
            return True
        if deadline is not None and time.monotonic() >= deadline:
            return False
        time.sleep(max(float(poll_s or 0.1), 0.05))


def run_gui_item(item: dict, *, confirm=None, guard=None,
                 verdict_confirm=None, log_sink=None) -> dict:
    """Launch one GUI flash item, then report the operator's Go / Stop.

    Order is Go / Stop first, then the process guard, then launch: a
    Stop must never start the third-party tool.  ``guard`` is the
    caller's three-way check when the GUI is already running:
    ``"continue"`` reuses it, ``"relaunch"`` waits for the operator to
    close it and launches a fresh instance, anything else aborts.
    ``verdict_confirm`` is the formal-FCT PASS / FAIL question after
    the flash: a Test-mode caller omits it and reports the launch.
    """
    from .flash_tool import launch_tool_gui

    gui = dict(item.get("gui") or {})
    tool_path = str(gui.get("tool_path") or "").strip()
    working_dir = str(gui.get("working_dir") or "").strip()
    arguments = str(gui.get("arguments") or "").strip()
    if not tool_path:
        return {"verdict": VERDICT_ERROR, "reason": "GUI tool path is empty",
                "command": tool_path, "working_dir": working_dir,
                "lines": [], "stdout": "", "stderr": "", "exit_code": None,
                "matched_keyword": "", "duration_s": 0.0,
                "timestamp": datetime.now().isoformat(timespec="seconds")}

    message = str(item.get("operator_message") or "").strip()
    if message:
        if confirm is None:
            return {"verdict": VERDICT_FAIL,
                    "reason": "Go/Stop confirm hook is not bound",
                    "command": tool_path, "working_dir": working_dir,
                    "lines": [], "stdout": "", "stderr": "",
                    "exit_code": None, "matched_keyword": "",
                    "duration_s": 0.0,
                    "timestamp": datetime.now().isoformat(timespec="seconds")}
        if not bool(confirm(item)):
            return {"verdict": VERDICT_FAIL, "reason": "human STOP",
                    "command": tool_path, "working_dir": working_dir,
                    "lines": [], "stdout": "", "stderr": "",
                    "exit_code": None, "matched_keyword": "",
                    "duration_s": 0.0,
                    "timestamp": datetime.now().isoformat(timespec="seconds")}

    action = "continue" if gui_process_running(tool_path) else ""
    if action:
        if guard is not None:
            action = str(guard(item) or "continue")
        if action == "relaunch":
            if not wait_for_gui_exit(tool_path):
                return {
                    "verdict": VERDICT_FAIL,
                    "reason": "third-party GUI did not close",
                    "command": tool_path, "working_dir": working_dir,
                    "lines": [], "stdout": "", "stderr": "",
                    "exit_code": None, "matched_keyword": "",
                    "duration_s": 0.0,
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                }
        elif action != "continue":
            return {"verdict": VERDICT_FAIL, "reason": "operator cancelled",
                    "command": tool_path, "working_dir": working_dir,
                    "lines": [], "stdout": "", "stderr": "",
                    "exit_code": None, "matched_keyword": "",
                    "duration_s": 0.0,
                    "timestamp": datetime.now().isoformat(timespec="seconds")}

    started = time.monotonic()
    if action != "continue":
        launched, detail = launch_tool_gui(tool_path, arguments=arguments,
                                           working_dir=working_dir)
        if not launched:
            return {"verdict": VERDICT_FAIL,
                    "reason": f"GUI launch failed: {detail}",
                    "command": tool_path, "working_dir": working_dir,
                    "lines": [detail], "stdout": detail, "stderr": "",
                    "exit_code": None, "matched_keyword": "",
                    "duration_s": round(time.monotonic() - started, 3),
                    "timestamp": datetime.now().isoformat(timespec="seconds")}
    else:
        detail = "reuse running GUI"
    if log_sink is not None:
        try:
            log_sink(f"firmware GUI {detail}")
        except Exception:      # noqa: BLE001 - logging never fails a step
            pass
    elapsed = round(time.monotonic() - started, 3)
    if verdict_confirm is not None:
        passed = bool(verdict_confirm(item))
        return {"verdict": VERDICT_PASS if passed else VERDICT_FAIL,
                "reason": "human PASS" if passed else "human FAIL",
                "command": tool_path, "working_dir": working_dir,
                "lines": [detail, "operator marked "
                          + ("PASS" if passed else "FAIL")],
                "stdout": detail, "stderr": "",
                "exit_code": None, "matched_keyword": "",
                "duration_s": elapsed,
                "timestamp": datetime.now().isoformat(timespec="seconds")}
    reason = "human GO" if message else "GUI launched"
    return {"verdict": VERDICT_PASS, "reason": reason,
            "command": tool_path, "working_dir": working_dir,
            "lines": [detail], "stdout": detail, "stderr": "",
            "exit_code": None, "matched_keyword": "",
            "duration_s": elapsed,
            "timestamp": datetime.now().isoformat(timespec="seconds")}


def run_item(item: dict, *, confirm=None, guard=None, verdict_confirm=None,
             log_sink=None, timeout_s: float = 60.0) -> dict:
    """Dispatch one item by its method (shared by Test and FCT)."""
    method = str(item.get("method") or "cli").lower()
    if method == "gui":
        return run_gui_item(item, confirm=confirm, guard=guard,
                            verdict_confirm=verdict_confirm,
                            log_sink=log_sink)
    cli = dict(item.get("cli") or {})
    return run_cli_item(item, confirm=confirm, log_sink=log_sink,
                        timeout_s=float(cli.get("timeout_s") or timeout_s
                                        or 60.0))


def item_snapshot(item: dict) -> dict:
    """A deep-enough copy for a sequence row (03 remains the source)."""
    import copy
    return copy.deepcopy(item or {})


def launch_tool_command(tool_path: str, working_dir: str = "",
                        arguments: str = "") -> str:
    """A human-readable command line for logs / report (not executed)."""
    parts = [str(tool_path or "")]
    if str(arguments or "").strip():
        parts.append(str(arguments).strip())
    line = " ".join(parts)
    if working_dir:
        line = f"cd {working_dir} && {line}"
    return line


def command_display(item: dict) -> str:
    """The command line shown in the report for either method."""
    method = str(item.get("method") or "cli")
    if method == "gui":
        gui = item.get("gui") or {}
        return launch_tool_command(str(gui.get("tool_path") or ""),
                                   str(gui.get("working_dir") or ""),
                                   str(gui.get("arguments") or ""))
    return str((item.get("cli") or {}).get("command") or "")


def working_dir_of(item: dict) -> str:
    branch = item.get("gui" if str(item.get("method") or "") == "gui"
                      else "cli") or {}
    return str(branch.get("working_dir") or "")


__all__ = [
    "VERDICT_PASS", "VERDICT_FAIL", "VERDICT_ERROR",
    "command_display", "gui_process_running", "item_snapshot",
    "run_cli_item", "run_gui_item", "run_item", "wait_for_gui_exit",
    "working_dir_of",
]

# unused import kept explicit for tooling
_ = os
