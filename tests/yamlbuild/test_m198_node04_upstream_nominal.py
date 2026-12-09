# -*- coding: utf-8 -*-
"""Node 02 nominal is authoritative for node 04 (2026-12-09).

Node 04 is always built after node 02.  When node 02's parse changes,
node 04 must discard its old rows and re-run the power/rail allocation
from the new source instead of keeping stale downstream assignments.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _parsed(nominal_v: str, nominal_hz: str = "24000.000 kHz") -> dict:
    return {
        "route": "excel",
        "gate_ok": True,
        "gate_error": "",
        "power_nets": ["SYS_5V0"],
        "clock_nets": ["CLK_24M"],
        "gnd_nets": [],
        "other_nets": [],
        "power": [
            {"net": "SYS_5V0", "test_point": "TP1", "nominal": nominal_v},
        ],
        "clock": [
            {"net": "CLK_24M", "test_point": "TP2",
             "nominal": nominal_hz},
        ],
        "net_details": {
            "SYS_5V0": {"test_point": "TP1", "nominal": nominal_v},
            "CLK_24M": {"test_point": "TP2", "nominal": nominal_hz},
        },
    }


def test_node02_nominal_overwrites_node04(qapp):
    wizard = YamlBuildWizard()
    try:
        wizard.model.set_parsed_nets(_parsed("4.900 V"))
        wizard.goto("equipment")
        panel = wizard._panels["equipment"]
        row = panel._config.power_rows[0]
        assert row.nominal_v == pytest.approx(4.9)
        assert row.tp == "TP1"
        clock = panel._config.clock_rows[0]
        assert clock.nominal_hz == pytest.approx(24e6)
        assert clock.tp == "TP2"
        rail = panel._config.rails.rows[0]
        assert rail.nominal_v == pytest.approx(4.9)
    finally:
        wizard.deleteLater()


def test_changed_node02_rebuilds_channel_and_rail_allocation(qapp):
    wizard = YamlBuildWizard()
    try:
        wizard.model.set_parsed_nets(_parsed("5.000 V"))
        wizard.goto("equipment")
        panel = wizard._panels["equipment"]
        panel._config.power_rows[0].channel = "daqm908a_2:7"
        panel._config.rails.rows[0].ai_channel = "U2355A AI09"
        wizard.model.set_station_resource(panel.values())

        wizard.model.set_parsed_nets(_parsed("4.800 V", "12000.000 kHz"))
        wizard._refresh_equipment_nets()
        row = panel._config.power_rows[0]
        assert row.nominal_v == pytest.approx(4.8)
        assert row.channel == "daqm908a_1:1"
        clock = panel._config.clock_rows[0]
        assert clock.nominal_hz == pytest.approx(12e6)
        rail = panel._config.rails.rows[0]
        assert rail.nominal_v == pytest.approx(4.8)
        assert rail.ai_channel == "U2355A AI01"
        assert rail.order == 1
    finally:
        wizard.deleteLater()


def test_unchanged_node02_keeps_operator_assignment(qapp):
    wizard = YamlBuildWizard()
    try:
        parsed = _parsed("5.000 V")
        wizard.model.set_parsed_nets(parsed)
        wizard.goto("equipment")
        panel = wizard._panels["equipment"]
        panel._config.power_rows[0].channel = "daqm908a_2:7"
        panel._config.rails.rows[0].ai_channel = "U2355A AI09"
        wizard.model.set_station_resource(panel.values())

        wizard.model.set_parsed_nets(_parsed("5.000 V"))
        wizard._refresh_equipment_nets()
        assert panel._config.power_rows[0].channel == "daqm908a_2:7"
        assert panel._config.rails.rows[0].ai_channel == "U2355A AI09"
    finally:
        wizard.deleteLater()


def test_source_signature_round_trips():
    from mtkgui.gui.yamlbuild.station_resource import (
        StationResource, emit_station_resource, parse_station_resource)
    cfg = StationResource()
    cfg.source_signature = "abc123"
    out = parse_station_resource(emit_station_resource(cfg))
    assert out.source_signature == "abc123"
