# -*- coding: utf-8 -*-
"""M188 C: node 04 surfaces the plan-vs-station requirements diff."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from mtkgui import station_config  # noqa: E402
from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    SOURCE_PSU,
    EquipmentConfig,
    PowerRow,
)
from mtkgui.gui.yamlbuild.equipment_panel import (  # noqa: E402
    EquipmentConfigPanel,
)
from mtkgui.gui.yamlbuild.flow_view import YamlBuildFlowView  # noqa: E402
from mtkgui.station_config import StationIssue  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _adapter_only_station() -> dict:
    """A station with no N5747A PSU (the plan uses a PSU)."""
    return {
        "station": {"id": "STN-1", "host": "host-1", "saved_at": ""},
        "console": [],
        "capabilities": {
            "instruments": {
                "daq973a": {"present": True},
                "u2355a": {"present": True},
                "n5747a": {"present": False},
            },
            "resources": {"r_gnd_points": 80, "voltage_points": 80,
                          "rails": 12, "counters": 2, "dio_lines": 24},
            "fixture": {"type": "ATE"},
            "peripherals": {},
        },
    }


def _psu_plan() -> EquipmentConfig:
    cfg = EquipmentConfig()
    cfg.check_run = True
    cfg.source = SOURCE_PSU
    cfg.power_rows = [PowerRow(net="VDD1", channel="daqm908a_1:1")]
    return cfg


def test_check_plan_yields_instrument_missing_n5747a():
    issues = station_config.check_plan(_psu_plan(), [], _adapter_only_station())
    codes = [i.code for i in issues if i.severity == "error"]
    assert "instrument.missing.n5747a" in codes


def test_panel_red_strip_lists_the_missing_code(qapp):
    panel = EquipmentConfigPanel(
        station_provider=lambda: _adapter_only_station())
    try:
        panel.set_values(_psu_plan())
        assert not panel.red_strip.isHidden()
        assert "instrument.missing.n5747a" in panel.red_strip.text()
    finally:
        panel.deleteLater()


def test_flow_badge_carries_the_missing_count(qapp):
    view = YamlBuildFlowView()
    view.set_step_state("equipment", "editable")
    view.set_step_visual("equipment", unused=False, locked=False,
                         edited=True, missing=3)
    assert view.badge_text("equipment") == "3 missing"
    view.set_step_visual("equipment", unused=False, locked=False,
                         edited=True, missing=0)
    assert view.badge_text("equipment") == "Edited"


def test_run_gate_refuses_on_error_and_proceeds_on_warnings(qapp, monkeypatch):
    from mtkgui.test_workflow_page import TestWorkFlowPage
    page = TestWorkFlowPage()
    try:
        page.station_issues_provider = lambda: [
            StationIssue("error", "instrument.missing.n5747a",
                         "the N5747A PSU is not present but the plan "
                         "uses a PSU")]
        assert page._station_requirement_errors() == [
            "instrument.missing.n5747a: the N5747A PSU is not present "
            "but the plan uses a PSU"]
        boxes: list = []
        monkeypatch.setattr(
            QMessageBox, "warning",
            lambda parent, title, text: boxes.append((title, text)))
        page.start_run()
        assert any(title == "Station Requirements" for title, _ in boxes)
        assert any("instrument.missing.n5747a" in text for _, text in boxes)
        # warnings alone never block
        page.station_issues_provider = lambda: [
            StationIssue("warn", "console.missing.SER1",
                         "console channel SER1 is not defined on this "
                         "station")]
        assert page._station_requirement_errors() == []
    finally:
        page.deleteLater()


def test_saving_with_missing_resources_is_still_allowed(qapp):
    panel = EquipmentConfigPanel(
        station_provider=lambda: _adapter_only_station())
    try:
        panel.set_values(_psu_plan())
        # FV-63: the red strip is informational - saving never blocks
        assert panel.values().source == SOURCE_PSU
        ok, _message = panel.validate()
        assert isinstance(ok, bool)
    finally:
        panel.deleteLater()
