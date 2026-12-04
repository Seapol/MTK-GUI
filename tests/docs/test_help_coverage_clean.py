# -*- coding: utf-8 -*-
"""M189 A — the help-coverage checker must exit 0 against this repo.

The checker is a global skill, not part of the repository, so the test
runs it as a subprocess (never imports it) and asserts a clean exit.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]


def _checker_script() -> Path | None:
    env = os.environ.get("MTKGUI_HELP_COVERAGE_SCRIPT")
    if env:
        path = Path(env).expanduser()
        if path.is_file():
            return path
    candidates = (
        Path.home()
        / "Library"
        / "Application Support"
        / "DoubaoWork"
        / "Default"
        / ".doubaowork"
        / "agent_mode"
        / "workspace"
        / ".user_skills"
        / "mtkgui-help-coverage"
        / "scripts"
        / "check_help_coverage.py",
    )
    for path in candidates:
        if path.is_file():
            return path
    return None


def test_help_coverage_is_clean() -> None:
    script = _checker_script()
    if script is None:
        pytest.skip("mtkgui-help-coverage skill is not installed")
    proc = subprocess.run(
        [sys.executable, str(script), "--repo", str(_REPO)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, (
        f"check_help_coverage.py exited {proc.returncode}\n"
        f"--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
    )
