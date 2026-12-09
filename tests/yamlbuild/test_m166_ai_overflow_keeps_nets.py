# -*- coding: utf-8 -*-
"""M166: the 12-AI overflow must not drop nets from the ICT sequence.

``allocated_testable()`` required the U2355A AI ``power_rails`` cell even
though the AI pool holds 12 channels and a board can carry 55+ rails:
four 96317 power nets were auto Do-Not-Test and silently lost their
R-GND + voltage tests, which need no AI channel at all.  M166 aligns the
gate with M19 and gives node 04 the same channel spelling the allocation
table and the runtime matcher use.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.station_resource import (  # noqa: E402
    StationResource,
    normalize_ai_channel,
    parse_station_resource,
    rail_ai_channel,
)
from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

#: the owner's 96317 shape: 16 power nets, 1 clock, 12 AI channels -
#: the four overflow nets are the ones the real workbook names
REAL_POWER = ([f"VDD_RAIL_{index:02d}" for index in range(1, 13)]
              + ["PMIC_LDO3_1V2_OUT", "VDD1", "VDD2", "VDDN"])
OVERFLOW = ["PMIC_LDO3_1V2_OUT", "VDD1", "VDD2", "VDDN"]
REAL_CLOCK = ["CLK_24M"]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _power_row(net: str, index: int) -> dict:
    return {"net": net,
            "impedance": f"DAQM908A #1 CH{100 + index}",
            "voltage": f"DAQM908A #1 CH{100 + index}",
            "power_rails": (f"U2355A AI{index:02d}"
                            if index <= 12 else "—")}


def _model_with_real_shape() -> YamlBuildModel:
    model = YamlBuildModel()
    testable = {net: {"category": "Power", "members": [f"TP{i}.1"]}
                for i, net in enumerate(REAL_POWER, start=1)}
    testable["CLK_24M"] = {"category": "Clock", "members": ["TP20.1"]}
    model.imported["testable_nets"] = testable
    model.set_channel_allocation({
        "power": [_power_row(net, i)
                  for i, net in enumerate(REAL_POWER, start=1)],
        "clock": [{"net": "CLK_24M", "se_clock_hz": "U2355A CTR0",
                   "band": "0.1 Hz ~ 6 MHz"}],
    })
    return model


def _seed(wizard, power, clock) -> None:
    wizard.model.set_parsed_nets({"route": "excel", "gate_ok": True,
                                  "gate_error": "",
                                  "power_nets": list(power),
                                  "clock_nets": list(clock),
                                  "gnd_nets": [], "other_nets": []})


# ------------------------------------------------------- allocated_testable
def test_allocated_testable_keeps_power_nets_without_an_ai_channel(qapp):
    model = YamlBuildModel()
    model.imported["testable_nets"] = {
        "VDD_3V3": {"category": "Power", "members": ["TP1.1"]},
        "VDD_NOCAP": {"category": "Power", "members": ["TP2.1"]},
        "VDD_NO_908A": {"category": "Power", "members": ["TP3.1"]},
        "CLK_24M": {"category": "Clock", "members": ["TP4.1"]},
        "GPIO_EN": {"category": "GPIO", "members": ["R1.1"]},
    }
    model.set_channel_allocation({
        "power": [
            {"net": "VDD_3V3", "impedance": "DAQM908A #1 CH101",
             "power_rails": "U2355A AI01",
             "voltage": "DAQM908A #1 CH101"},
            # M166: R-GND + voltage are enough - the AI cell is optional
            {"net": "VDD_NOCAP", "impedance": "DAQM908A #1 CH102",
             "power_rails": "—", "voltage": "DAQM908A #1 CH102"},
            # no DAQM908A resource at all -> still Do-Not-Test
            {"net": "VDD_NO_908A", "impedance": "—",
             "power_rails": "U2355A AI03", "voltage": "—"},
        ],
        "clock": [{"net": "CLK_24M", "se_clock_hz": "U2355A CTR0",
                   "band": "0.1 Hz ~ 6 MHz"}],
        "gpio": [{"net": "GPIO_EN", "dio_channel": "U2355A DIO01"}],
    })
    got = model.allocated_testable()
    assert set(got) == {"VDD_3V3", "VDD_NOCAP", "CLK_24M", "GPIO_EN"}
    # the clock / gpio requirements are unchanged
    model.set_channel_allocation({})
    assert model.allocated_testable() == {}


def test_96317_all_sixteen_power_nets_stay_testable(qapp):
    model = _model_with_real_shape()
    allocated = model.allocated_testable()
    assert len(allocated) == 17
    assert all(net in allocated for net in OVERFLOW)
    # the waveform scope is unchanged: only 12 rails have an AI channel
    from mtkgui.main_window import MainWindow
    rails = MainWindow._rails_from_allocation(
        model.get_channel_allocation())
    assert len(rails) == 12
    assert not (set(OVERFLOW) & {rail["name"] for rail in rails})


# ------------------------------------------------------- one spelling
def test_node04_rail_channel_uses_the_allocation_spelling(qapp):
    assert rail_ai_channel(1) == "U2355A AI01"
    assert rail_ai_channel(12) == "U2355A AI12"
    assert rail_ai_channel(13) == ""
    wizard = YamlBuildWizard()
    try:
        _seed(wizard, ["VDD_3V3", "VDD_1V8"], REAL_CLOCK)
        wizard.goto("equipment")
        panel = wizard._panels["equipment"]
        rows = panel._config.rails.rows
        assert [row.ai_channel for row in rows] == \
            ["U2355A AI01", "U2355A AI02"]
        assert panel.rails_table.cellWidget(0, 2).currentText() == \
            "U2355A AI01"
        # the equipment export carries the same string
        from mtkgui.gui.yamlbuild.station_resource import \
            emit_station_resource
        exported = emit_station_resource(panel.values())
        assert [row["ai_channel"] for row in
                exported["channels"]["rails"]["rows"]] == \
            ["U2355A AI01", "U2355A AI02"]
    finally:
        wizard.deleteLater()


def test_legacy_u2355a_ai_channel_is_normalised_on_import(qapp):
    assert normalize_ai_channel("u2355a:ai1") == "U2355A AI01"
    assert normalize_ai_channel("u2355a:ai12") == "U2355A AI12"
    assert normalize_ai_channel("U2355A AI03") == "U2355A AI03"
    assert normalize_ai_channel("") == ""
    config = parse_station_resource({
        "channels": {"rails": {"rows": [
            {"rail": "VDD1", "ai_channel": "u2355a:ai1"},
            {"rail": "VDD2", "ai_channel": "u2355a:ai12"},
            {"rail": "VDD3", "ai_channel": "U2355A AI03"},
            {"rail": "VDD4"},
        ]}}})
    assert [row.ai_channel for row in config.rails.rows] == \
        ["U2355A AI01", "U2355A AI12", "U2355A AI03", ""]


# ------------------------------------------------------- node 05 keeps them
def test_node05_sequence_carries_r_gnd_and_voltage_for_uncaptured_rails(
        qapp):
    wizard = YamlBuildWizard()
    try:
        _seed(wizard, REAL_POWER, REAL_CLOCK)
        wizard.goto("equipment")          # node 04 fills from the parse
        panel = wizard._panels["build_ict"]
        wizard._seed_build_ict(panel)     # node 05 re-seeds from node 04
        steps = panel.sequence()
        names = [step.name for step in steps]
        assert len([name for name in names
                    if name.startswith("R-GND - ")]) == 16
        assert len([name for name in names
                    if name.startswith("Power Voltage - ")]) == 16
        assert len([name for name in names
                    if name.startswith("Clock Hz - ")]) == 1
        for net in OVERFLOW:
            assert f"R-GND - {net}" in names
            assert f"Power Voltage - {net}" in names
        # and the generated v1 sequence agrees: the four nets are testable
        from mtkgui.gui.yamlbuild.ict_sequence import generate_sequence
        model = _model_with_real_shape()
        rows = generate_sequence(model.allocated_testable(),
                                 model.get_channel_allocation())
        seq_names = [row[1] for row in rows]
        for net in OVERFLOW:
            assert f"R-GND - {net}" in seq_names
            assert f"Power Voltage - {net}" in seq_names
    finally:
        wizard.deleteLater()
