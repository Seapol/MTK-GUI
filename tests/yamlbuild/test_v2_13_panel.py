# -*- coding: utf-8 -*-
"""v2-13 (node 06) Build FCT Test Sequence Qt panel."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from mtkgui.engine.step_types import CATEGORY_CONSOLE  # noqa: E402
from mtkgui.gui.yamlbuild.fct_build import (  # noqa: E402
    FctSequence,
    FctStep,
    build_fct_sequence,
)
from mtkgui.gui.yamlbuild.fct_sequence_v2_panel import (  # noqa: E402
    BuildFctSequencePanel)


def test_panel_renders_sequence():
    panel = BuildFctSequencePanel()
    try:
        panel.set_sequence(build_fct_sequence("x", flash_mode="gui"))
        # fat flash + default body + oobe flash + power off + reset
        assert panel.table.rowCount() == 5
        # column 2 shows the friendly type label; the step types stay
        # the routing keys the runner consumes
        assert [step.type for step in panel.sequence().steps] == [
            "flash", "ok", "flash", "power_off", "reset_instruments"]
        assert panel.table.item(0, 2).text() == "Firmware Flash"
    finally:
        panel.deleteLater()


def test_panel_edit_emits_changed():
    panel = BuildFctSequencePanel()
    try:
        panel.set_sequence(build_fct_sequence("x", flash_mode="gui"))
        panel.table.setCurrentCell(0, 0)
        changed = []
        panel.content_changed.connect(lambda: changed.append(True))
        panel.edit_name.setText("Renamed FAT")
        assert changed
        assert panel.sequence().steps[0].name == "Renamed FAT"
    finally:
        panel.deleteLater()


def test_panel_validate():
    panel = BuildFctSequencePanel()
    try:
        panel.set_sequence(build_fct_sequence("x", flash_mode="gui"))
        assert panel.validate() == (True, "")
        dup = FctSequence(name="dup", steps=[
            FctStep(name="a", category=CATEGORY_CONSOLE, type="serial"),
            FctStep(name="a", category=CATEGORY_CONSOLE, type="serial"),
        ])
        panel.set_sequence(dup)
        ok, msg = panel.validate()
        assert not ok
        assert "duplicate" in msg
    finally:
        panel.deleteLater()


def test_panel_advanced_signal():
    panel = BuildFctSequencePanel()
    try:
        emitted = []
        panel.advanced_requested.connect(lambda: emitted.append(True))
        panel.btn_advanced.click()
        assert emitted
    finally:
        panel.deleteLater()
