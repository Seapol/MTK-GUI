# -*- coding: utf-8 -*-
"""M189 B — removed UI controls must not linger in the User Guide.

Each removed control name is its own test so a failure names the exact
string. ``version_history.md`` records history and is excluded.
"""
from __future__ import annotations

from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]


def _help_md_files() -> list[Path]:
    return [
        p for p in sorted((_REPO / "docs" / "help").rglob("*.md"))
        if p.name != "version_history.md"
    ]


def _offenders(needle: str) -> list[str]:
    return [
        str(p) for p in _help_md_files()
        if needle in p.read_text(encoding="utf-8")
    ]


def test_no_save_as_new_yaml() -> None:
    assert _offenders("Save as new yaml") == []


def test_no_apply_and_save_yaml() -> None:
    assert _offenders("Apply & Save Yaml") == []


def test_no_rts_cts() -> None:
    assert _offenders("RTS/CTS") == []


def test_no_dtr_rts() -> None:
    assert _offenders("DTR/RTS") == []
