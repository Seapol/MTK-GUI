# -*- coding: utf-8 -*-
"""M188 A: node 04 is displayed as Station Resources.

The internal key stays ``equipment``; only the user-facing name changes.
This test reads every source / help file (no shell) and asserts the old
``Equipment Config`` string is gone everywhere it used to appear.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from mtkgui.gui.yamlbuild import steps_v2  # noqa: E402

REPO = Path(__file__).resolve().parents[2]

#: the files/dirs the spec says must carry zero "Equipment Config"
_CHECKED = [
    REPO / "mtkgui",
    REPO / "docs" / "help" / "steps",
    REPO / "docs" / "help" / "09_yaml_build.md",
    REPO / "docs" / "help" / "01_overview.md",
    REPO / "docs" / "help" / "15_example_ict.md",
    REPO / "docs" / "help" / "16_example_fct.md",
    REPO / "docs" / "help" / "17_tips_and_troubleshooting.md",
]


def test_step_label_is_station_resources():
    assert steps_v2.step_label("equipment") == "04 · Station Resources"


def test_equipment_config_string_is_gone_from_source_and_help():
    hits: list[str] = []
    for entry in _CHECKED:
        path = Path(entry)
        if path.is_dir():
            files = [f for f in path.rglob("*")
                     if f.suffix in (".py", ".md")]
        else:
            files = [path]
        for file in files:
            if "Equipment Config" in file.read_text(encoding="utf-8"):
                hits.append(str(file.relative_to(REPO)))
    assert hits == []
