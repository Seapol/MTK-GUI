# -*- coding: utf-8 -*-
"""M173: node 04 seed gaps - test points, clock net identity, precision.

The M167 seed carried the power NAMES only, accepted a workbook component
description as a clock "net", exported float noise (3.3032999999999997)
and kept the R-GND threshold at the dataclass constant.  These tests pin
the lookup hand-off, the clock-description rejection / resolution, the
three-decimal window and the rail-derived R-GND threshold.
"""
from __future__ import annotations

import json

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    EquipmentConfig,
    ClockRow,
    emit_equipment_config,
    r_gnd_threshold,
    validate,
)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

#: the owner's 96317 clock line - a component description, not a net
XTAL_DESCRIPTION = "XTAL 32.768KHZ 7PF 20PPM -- SMT"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _parse(power=None, clock=None, points=None) -> dict:
    """A Route-B-shaped parse result with the M173 lookup entries."""
    power = list(power or ["SYS_5V0", "DCDC_3V3", "MCU_1V8", "VDDN"])
    clock = list(clock or [])
    points = dict(points or {})
    details = {}
    power_entries = []
    for index, net in enumerate(power, start=1):
        point = points.get(net, f"TP{index}.1")
        details[net] = {"test_point": point, "nominal": "",
                        "limits": "> 10" if net == "SYS_5V0" else ""}
        power_entries.append({
            "net": net, "test_point": point,
            "impedance_expect": 10.0 if net == "SYS_5V0" else 0.0})
    clock_entries = []
    for index, net in enumerate(clock, start=1):
        point = points.get(net, f"TP2{index}.1")
        details[net] = {"test_point": point, "nominal": "", "limits": ""}
        clock_entries.append({"net": net, "test_point": point})
    return {"route": "excel", "gate_ok": True, "gate_error": "",
            "power_nets": power, "clock_nets": clock,
            "gnd_nets": [], "other_nets": [],
            "power": power_entries, "clock": clock_entries,
            "net_details": details}


def _wizard(parsed: dict, clock_candidates: dict | None = None) \
        -> YamlBuildWizard:
    wizard = YamlBuildWizard()
    config = EquipmentConfig()
    config.check_run = True
    wizard.model.set_equipment_config(config)
    if clock_candidates:
        wizard.model.imported["testable_nets"] = dict(clock_candidates)
    wizard.model.set_parsed_nets(parsed)
    wizard.goto("equipment")
    return wizard


def _row(panel, net: str):
    return next(r for r in panel._config.power_rows if r.net == net)


# --------------------------------------------------------- test points
def test_power_rows_carry_the_parsed_test_point(qapp):
    wizard = _wizard(_parse(
        power=["SYS_5V0", "DCDC_3V3"],
        points={"SYS_5V0": "TP35.1", "DCDC_3V3": ""}))
    try:
        panel = wizard._panels["equipment"]
        row = _row(panel, "SYS_5V0")
        assert row.tp == "TP35.1"
        index = panel._config.power_rows.index(row)
        assert panel.rgnd_table.item(index, 1).text() == "TP35.1"
        # a net whose source has no point reads "—" with the reason
        index = panel._config.power_rows.index(_row(panel, "DCDC_3V3"))
        assert _row(panel, "DCDC_3V3").tp == ""
        assert panel.rgnd_table.item(index, 1).text() == "—"
        assert "No test point" in panel.rgnd_table.item(index, 1).toolTip()
    finally:
        wizard.deleteLater()


def test_operator_test_point_survives_a_reparse(qapp):
    wizard = _wizard(_parse(power=["SYS_5V0"]))
    try:
        panel = wizard._panels["equipment"]
        panel.rgnd_table.item(0, 1).setText("TP_CUSTOM")
        assert _row(panel, "SYS_5V0").tp == "TP_CUSTOM"
        wizard.model.set_parsed_nets(_parse(power=["SYS_5V0"]))
        wizard._refresh_equipment_nets()
        assert _row(panel, "SYS_5V0").tp == "TP_CUSTOM"
    finally:
        wizard.deleteLater()


# ------------------------------------------------------ clock identity
def test_clock_description_is_not_accepted_as_a_net_name(qapp):
    wizard = _wizard(_parse(clock=[XTAL_DESCRIPTION]))
    try:
        panel = wizard._panels["equipment"]
        row = panel._config.clock_rows[0]
        assert row.net == ""                       # never the description
        assert row.unverified is True
        assert row.source_text == XTAL_DESCRIPTION
        assert "unverified: source text is a component description" in \
            panel.clock_table.item(0, 0).text()
        ok, message = validate(wizard.model.get_equipment_config())
        assert ok is False
        assert message == (
            "clock row: no net name - the source line "
            f'"{XTAL_DESCRIPTION}" is a component description')
    finally:
        wizard.deleteLater()


def test_clock_net_resolved_from_the_netlist_candidates(qapp):
    wizard = _wizard(
        _parse(clock=[XTAL_DESCRIPTION]),
        clock_candidates={"CLK_32K": {"category": "Clock",
                                      "members": ["Y1.1"]}})
    try:
        panel = wizard._panels["equipment"]
        row = panel._config.clock_rows[0]
        assert row.net == "CLK_32K"
        assert row.unverified is True
        assert row.source_text == XTAL_DESCRIPTION
        assert row.nominal_hz == pytest.approx(32e3)
        assert row.resource == "daqm907a:totalizer"
        assert panel.clock_table.item(0, 0).text() == (
            "CLK_32K (unverified: source text is a component description)")
        ok, message = validate(wizard.model.get_equipment_config())
        assert ok is True, message
    finally:
        wizard.deleteLater()


# ---------------------------------------------------------- precision
def test_limits_are_rounded_to_three_decimals(qapp):
    wizard = _wizard(_parse(power=["DCDC_3V3", "MCU_1V8"]))
    try:
        panel = wizard._panels["equipment"]
        row = _row(panel, "DCDC_3V3")
        assert (row.min_v, row.max_v) == (3.297, 3.303)
        assert _row(panel, "MCU_1V8").min_v == 1.798
        assert _row(panel, "MCU_1V8").max_v == 1.802
        doc = emit_equipment_config(wizard.model.get_equipment_config())
        exported = json.dumps(doc)
        assert "3.3032999999999997" not in exported
        power = doc["channels"]["power"]
        assert power[0]["min_v"] == 3.297
        assert power[0]["max_v"] == 3.303
        # the rails follow the same rounded window
        rail = next(r for r in doc["channels"]["rails"]["rows"]
                    if r["rail"] == "DCDC_3V3")
        assert (rail["min_v"], rail["max_v"]) == (3.297, 3.303)
    finally:
        wizard.deleteLater()


# ------------------------------------------------------------ R-GND
def test_r_gnd_threshold_follows_the_rail_current(qapp):
    assert r_gnd_threshold(5.0, 3.0) == (1.67, "5.0 V / 3.0 A -> 1.67 Ω")
    wizard = _wizard(_parse(power=["SYS_5V0"]))
    try:
        panel = wizard._panels["equipment"]
        row = _row(panel, "SYS_5V0")
        assert row.r_gnd_min_ohm == pytest.approx(1.67)
        assert row.impedance_expect == pytest.approx(10.0)
        index = panel._config.power_rows.index(row)
        assert panel.rgnd_table.item(index, 2).text() == "1.67"
        assert panel.rgnd_table.item(index, 2).toolTip() == \
            "5.0 V / 3.0 A -> 1.67 Ω"
    finally:
        wizard.deleteLater()


def test_r_gnd_default_without_a_rail_current(qapp):
    assert r_gnd_threshold(0.0, 3.0) == (
        30.0, "default 30 Ω (no rail current set)")
    assert r_gnd_threshold(5.0, 0.0) == (
        30.0, "default 30 Ω (no rail current set)")
    wizard = _wizard(_parse(power=["VDDN"]))
    try:
        panel = wizard._panels["equipment"]
        row = _row(panel, "VDDN")
        assert row.r_gnd_min_ohm == pytest.approx(30.0)
        index = panel._config.power_rows.index(row)
        assert panel.rgnd_table.item(index, 2).toolTip() == \
            "default 30 Ω (no rail current set)"
    finally:
        wizard.deleteLater()


def test_unresolved_clock_row_is_not_exported_as_a_net(qapp):
    """The description never travels into the YAML as a net name."""
    config = EquipmentConfig(check_run=True)
    config.clock_rows = [ClockRow(net="", unverified=True,
                                  source_text=XTAL_DESCRIPTION)]
    doc = emit_equipment_config(config)
    assert doc["channels"]["clock"][0]["net"] == ""
    ok, message = validate(config)
    assert ok is False and "component description" in message
