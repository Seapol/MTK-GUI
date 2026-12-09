# -*- coding: utf-8 -*-
"""Node 03/06 shared flash executor: CLI judge + Go / Stop ordering."""
from __future__ import annotations

from pathlib import Path

from mtkgui.engine.firmware_flash import (
    run_cli_item,
    run_gui_item,
    wait_for_gui_exit,
)


def _cli(tmp_path: Path, command: str, **extra) -> dict:
    item = {
        "id": "fw_1", "name": "FAT", "method": "cli",
        "operator_message": "", "cli": {
            "working_dir": str(tmp_path), "command": command,
            "pass_keywords": ["PASS"], "fail_keywords": ["FAIL"],
        },
    }
    item.update(extra)
    return item


def test_cli_pass_keyword_is_the_verdict(tmp_path):
    result = run_cli_item(_cli(tmp_path, "printf 'boot\\nPASS\\n'"))
    assert result["verdict"] == "PASS"
    assert result["matched_keyword"] == "PASS"
    assert result["exit_code"] == 0
    assert "PASS" in result["lines"]


def test_cli_missing_pass_keyword_fails(tmp_path):
    result = run_cli_item(_cli(tmp_path, "printf 'done\\n'"))
    assert result["verdict"] == "FAIL"
    assert result["reason"] == "pass keyword not found"


def test_cli_go_stop_runs_before_the_command(tmp_path):
    marker = tmp_path / "ran.txt"
    item = _cli(tmp_path, f"printf ran > {marker}", operator_message="Check")
    stopped = run_cli_item(item, confirm=lambda _item: False)
    assert stopped["verdict"] == "FAIL"
    assert stopped["reason"] == "human STOP"
    assert not marker.exists()
    started = run_cli_item(item, confirm=lambda _item: True)
    assert marker.exists()
    assert started["verdict"] == "FAIL"      # command itself prints no PASS


def test_cli_idle_timeout_fails_after_no_new_output(tmp_path):
    result = run_cli_item(
        _cli(tmp_path, "printf 'boot\\n'; sleep 2"), timeout_s=0.3)
    assert result["verdict"] == "FAIL"
    assert "idle timeout" in result["reason"].lower()
    assert result["duration_s"] < 3.0


def test_cli_continuous_output_never_triggers_idle_timeout(tmp_path):
    command = ("for i in 1 2 3 4 5 6; do printf 'tick\\n'; "
               "sleep 0.25; done")
    result = run_cli_item(_cli(tmp_path, command), timeout_s=0.6)
    assert result["verdict"] == "FAIL"          # no PASS keyword
    assert result["reason"] == "pass keyword not found"
    assert "idle timeout" not in result["reason"].lower()


def test_gui_exit_wait_has_no_default_timeout(monkeypatch):
    states = iter([True, True, False])

    monkeypatch.setattr("mtkgui.engine.firmware_flash.gui_process_running",
                        lambda _path: next(states))
    assert wait_for_gui_exit("/tmp/flasher.exe", poll_s=0.01) is True


def test_gui_go_stop_precedes_launch(monkeypatch):
    calls: list[str] = []

    def fake_launch(path, arguments="", working_dir=""):
        calls.append("launch")
        return True, "started"

    monkeypatch.setattr("mtkgui.engine.flash_tool.launch_tool_gui",
                        fake_launch)
    monkeypatch.setattr("mtkgui.engine.firmware_flash.gui_process_running",
                        lambda _path: False)
    item = {
        "id": "fw_2", "name": "OOBE", "method": "gui",
        "operator_message": "Connect the programmer",
        "gui": {"working_dir": "/tmp", "tool_path": "/tmp/flasher.exe",
                "arguments": ""},
    }
    stopped = run_gui_item(item, confirm=lambda _item: False)
    assert stopped["verdict"] == "FAIL"
    assert stopped["reason"] == "human STOP"
    assert calls == []
    passed = run_gui_item(item, confirm=lambda _item: True)
    assert passed["verdict"] == "PASS"
    assert passed["reason"] == "human GO"
    assert calls == ["launch"]


def test_gui_formal_flash_takes_the_operator_pass_fail(monkeypatch):
    calls = []

    def fake_launch(path, arguments="", working_dir=""):
        calls.append("launch")
        return True, "started"

    monkeypatch.setattr("mtkgui.engine.flash_tool.launch_tool_gui",
                        fake_launch)
    monkeypatch.setattr("mtkgui.engine.firmware_flash.gui_process_running",
                        lambda _path: False)
    item = {"id": "fw_3", "name": "FAT", "method": "gui",
            "operator_message": "",
            "gui": {"working_dir": "/tmp", "tool_path": "/tmp/flasher.exe",
                    "arguments": ""}}
    failed = run_gui_item(item, verdict_confirm=lambda _item: False)
    assert failed["verdict"] == "FAIL"
    assert failed["reason"] == "human FAIL"
    assert "operator marked FAIL" in failed["lines"]
    passed = run_gui_item(item, verdict_confirm=lambda _item: True)
    assert passed["verdict"] == "PASS"
    assert passed["reason"] == "human PASS"
    assert calls == ["launch", "launch"]
