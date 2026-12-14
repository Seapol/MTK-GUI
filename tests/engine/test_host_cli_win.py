# -*- coding: utf-8 -*-
"""M240: the host CLI contract on the Windows host.

``test_host_cli.py`` drives ``HostCliRunner`` through a POSIX shell
(``echo`` / ``printenv`` / ``sw_vers`` / ``sleep``); ``shell=True``
means cmd.exe on Windows, so those commands cannot exercise the
contract there.  This module pins the SAME contract with commands a
Windows station really has, so the platform is covered rather than
silently skipped.
"""
from __future__ import annotations

import sys

import pytest

from mtkgui.engine.host_cli import HostCliRunner

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows host CLI only")


@pytest.fixture
def runner():
    logs: list = []
    return HostCliRunner(log_sink=logs.append, station_id="ST01",
                         user="tester"), logs


def test_win_runner_echo_roundtrip(runner):
    r, logs = runner
    res = r.run("echo Success {{name}}", {"name": "x"})
    assert res.verdict == "Pass" and res.exit_code == 0
    assert "Success x" in res.lines
    assert any("[ST01]" in line and "[tester]" in line for line in logs)


def test_win_runner_stderr_split(runner):
    r, _ = runner
    res = r.run("echo out & echo err 1>&2", require_exit_zero=True)
    # cmd's echo leaves a trailing space before the ``&`` separator.
    lines = [line.strip() for line in res.lines]
    assert "out" in lines
    assert "[stderr] err" in lines


def test_win_runner_exit_code_is_the_verdict(runner):
    r, _ = runner
    res = r.run("exit /b 3", require_exit_zero=True)
    assert res.verdict == "Fail" and res.exit_code == 3


def test_win_runner_missing_command(runner):
    r, _ = runner
    res = r.run("nonexistent_cmd_xyz_123", require_exit_zero=True)
    assert res.verdict == "Fail" and res.exit_code != 0


def test_win_runner_timeout_kills(runner):
    import time

    r, _ = runner
    t0 = time.monotonic()
    res = r.run("ping -n 30 127.0.0.1 > NUL", timeout_s=1.5,
                require_exit_zero=True)
    assert res.verdict == "Fail"
    assert any("timeout" in line for line in res.lines)
    assert time.monotonic() - t0 < 8


def test_win_runner_env_extra(runner):
    r, _ = runner
    res = r.run("echo %MTK_TEST_VAR%", env_extra={"MTK_TEST_VAR": "42"})
    assert "42" in res.lines


def test_win_runner_regex_extract_real_command(runner):
    """A real Windows command: the OS version must be extracted."""
    r, _ = runner
    res = r.run("ver", regex_extracts={"os_version": r"\[Version ([\d.]+)\]"})
    assert res.exit_code == 0
    assert res.items.get("os_version")
