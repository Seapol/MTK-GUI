# -*- coding: utf-8 -*-
"""M262: node 05 keeps a released sequence; clock unit follows the row."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QDialog, QDoubleSpinBox, QLabel

from mtkgui import project_config
from mtkgui.gui.yamlbuild.ict_sequence_v2 import (
    KIND_CLOCK_HZ,
    KIND_RGND,
    IctStep,
    emit_sequence,
    parse_sequence,
    to_engine_cases,
)
from mtkgui.gui.yamlbuild.ict_sequence_v2_panel import (
    BuildIctSequencePanel,
    _edit_ict_row,
)
from mtkgui.gui.yamlbuild.model import YamlBuildModel
from mtkgui.gui.yamlbuild.station_resource import StationResource
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard

REPO = Path(__file__).resolve().parents[2]
ICT = (REPO / "examples" / "ict_96624"
       / "S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _release_model() -> YamlBuildModel:
    doc = project_config.load_config(ICT)
    model = YamlBuildModel()
    assert model.apply_yaml_dict(doc, validate_no_ui=False) == []
    return model


def test_release_sequence_not_overwritten_when_node05_opens(qapp,
                                                               monkeypatch):
    model = _release_model()
    saved = model.get_ict_test_cases()
    assert len(saved) == 34
    wizard = YamlBuildWizard(model)
    try:
        panel = wizard._panels["build_ict"]
        assert len(panel.sequence()) == 34
        assert [s.name for s in panel.sequence()][:3] == [
            "Init Instruments", "Fixture Ready", "R-GND - 12V_DECT_1"]
        assert model.get_ict_test_cases() == saved
        # opening the dialog / refreshing must not regenerate or overwrite
        wizard.current = "build_ict"
        wizard._refresh()
        assert len(panel.sequence()) == 34
        assert model.get_ict_test_cases() == saved
        from unittest import mock
        monkeypatch.setattr(QDialog, "exec",
                            lambda *a, **k: QDialog.DialogCode.Rejected)
        with mock.patch.object(wizard, "_seed_build_ict") as seed:
            wizard._open_step_dialog("build_ict")
            seed.assert_not_called()
        assert model.get_ict_test_cases() == saved
    finally:
        wizard.deleteLater()


def test_node05_reset_still_regenerates_after_restore(qapp):
    model = _release_model()
    wizard = YamlBuildWizard(model)
    try:
        panel = wizard._panels["build_ict"]
        assert len(panel.sequence()) == 34
        panel._on_reset()
        # node 04 parsed 82 power nets -> generated sequence is longer
        # than the 34-row authored release, and the model follows.
        assert len(panel.sequence()) != 34
        assert len(model.get_ict_test_cases()) == len(
            panel.engine_cases(model.get_station_resource()))
    finally:
        wizard.deleteLater()


def test_parse_sequence_roundtrips_engine_cases():
    steps = [
        IctStep(name="R-GND - 3V3", kind=KIND_RGND, net="3V3",
                unit="Ω", min_val="1.500", max_val=""),
        IctStep(name="Clock Hz - CLK_24M", kind=KIND_CLOCK_HZ,
                net="CLK_24M", unit="kHz", expected="24000.000",
                min_val="23998.800", max_val="24001.200", ppm="50"),
    ]
    station = StationResource()
    cases = to_engine_cases(steps, station)
    assert cases[0]["kind"] == KIND_RGND
    back = parse_sequence(cases)
    assert [s.name for s in back] == [s.name for s in steps]
    assert back[0].min_val == "1.500" and back[0].max_val == ""
    assert back[1].min_val == "23998.800"
    assert back[1].max_val == "24001.200"
    assert back[1].unit == "kHz"

    # legacy Hz row stays Hz with its numbers untouched
    legacy = parse_sequence([{
        "name": "Clock Hz - EXTAL", "kind": "test", "enable": True,
        "timeout_ms": 5000, "unit": "Hz",
        "threshold_min": "32766.4", "threshold_max": "32769.6"}])
    assert legacy[0].kind == KIND_CLOCK_HZ and legacy[0].net == "EXTAL"
    assert legacy[0].unit == "Hz"
    assert legacy[0].min_val == "32766.4"
    assert legacy[0].max_val == "32769.6"
    assert emit_sequence(legacy)[0]["net"] == "EXTAL"


def test_clock_editor_labels_follow_unit(qapp, monkeypatch):
    labels = []

    def fake_exec(dlg):
        labels.extend(lbl.text() for lbl in dlg.findChildren(QLabel))
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, "exec", fake_exec)
    generated = IctStep(name="Clock Hz - CLK_24M", kind=KIND_CLOCK_HZ,
                        net="CLK_24M", unit="kHz")
    assert _edit_ict_row(None, generated) is False
    assert "Expected (kHz)" in labels and "Min (kHz)" in labels

    labels.clear()
    legacy = IctStep(name="Clock Hz - EXTAL", kind=KIND_CLOCK_HZ,
                     net="EXTAL", unit="Hz", min_val="32766.4",
                     max_val="32769.6")
    assert _edit_ict_row(None, legacy) is False
    assert "Expected (Hz)" in labels and "Max (Hz)" in labels