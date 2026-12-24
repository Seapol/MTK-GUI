# -*- coding: utf-8 -*-
"""M185 D: the help pages describe the node window controls and node 07
outputs, and no longer name the removed save buttons."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from mtkgui.gui import help_content as hc  # noqa: E402

NODE07 = hc.HELP_ROOT / "steps" / "07_apply_save.md"
YAML_BUILD = hc.HELP_ROOT / "09_yaml_build.md"


def _read(path) -> str:
    return path.read_text(encoding="utf-8")


def test_node07_page_drops_the_removed_buttons():
    text = _read(NODE07)
    assert "Save as new yaml" not in text
    assert "Apply_Save yaml" not in text


def test_yaml_build_page_documents_the_window_controls():
    text = _read(YAML_BUILD)
    assert "## Node window controls" in text
    normalised = " ".join(text.split())
    for caption in ("← Back", "Lock & Next →", "Save Draft", "Exit"):
        assert caption in normalised, caption
    assert "⤢ Maximize" not in text
    assert "Draft NOT saved: <reason>" in text


def test_export_paragraph_names_the_workbook():
    text = _read(YAML_BUILD)
    for sheet in ("Info", "R-GND", "Voltage", "Clock"):
        assert sheet in text, sheet
    assert "MTK_ICT_<CoreID>_<Part#>_<revHW>_rev-<plan_version>.xlsx" in text
