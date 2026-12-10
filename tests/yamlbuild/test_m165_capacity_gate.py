# -*- coding: utf-8 -*-
"""M165 commit 2: honest U2355A capacity, the parsed-but-unallocated
gate and the 12-AI overflow label.

The U2355A is ``12 AI / 2 counters / 24 DIO`` (the AI bank is the
power-rail capture bank).  ``validate`` refuses a project whose node 02
parse produced nets while node 04 holds no allocation, and rails 13..N
say WHY they stay not tested instead of silently dropping out.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.station_resource import (  # noqa: E402
    AI_PER_U2355A,
    DIO_PER_U2355A,
    ClockRow,
    StationResource,
    INSTRUMENT_LABEL,
    PowerRow,
    RailRow,
    capacity_components,
    capacity_line,
    default_config,
    validate,
)
from mtkgui.gui.yamlbuild.station_panel import (  # noqa: E402
    StationResourcePanel,
)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

#: the real 96317 shape: 16 power nets + 1 SE clock
REAL_POWER = [f"VDD_RAIL_{index:02d}" for index in range(1, 17)]
REAL_CLOCK = ["CLK_24M"]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _seed(wizard, power, clock, equipment=None) -> None:
    wizard.model.set_parsed_nets({"route": "excel", "gate_ok": True,
                                  "gate_error": "",
                                  "power_nets": list(power),
                                  "clock_nets": list(clock),
                                  "gnd_nets": [], "other_nets": []})
    if equipment is not None:
        wizard.model.set_station_resource(equipment)


def _panel(wizard):
    wizard.goto("equipment")
    return wizard._panels["equipment"]


def _checked() -> StationResource:
    """An equipment config whose instrument check already ran (M131)."""
    config = StationResource()
    config.check_run = True
    return config


# ------------------------------------------------- honest U2355A inventory
def test_u2355a_inventory_label_and_capacity_line_report_ai_dio_counters(
        qapp):
    assert (AI_PER_U2355A, DIO_PER_U2355A) == (12, 24)
    assert INSTRUMENT_LABEL["u2355a"] == \
        "U2355A  12 AI / 2 counters / 24 DIO"
    cap = capacity_components(default_config().instruments)
    assert (cap["ai"], cap["dio_u2355a"], cap["counters"]) == (12, 24, 2)
    assert capacity_line(default_config().instruments) == (
        "80 V/Ohm pts | 8 DIO out / 8 DIO in (907A) | "
        "12 AI + 24 DIO + 2 counters (U2355A) | 1 PSU")
    panel = StationResourcePanel()
    try:
        assert panel.lbl_capacity.text() == \
            capacity_line(default_config().instruments)
    finally:
        panel.deleteLater()


def test_unchecking_u2355a_zeroes_ai_dio_and_rail_channels(qapp):
    panel = StationResourcePanel()
    try:
        config = StationResource()
        config.check_run = True
        config.rails.rows = [
            RailRow(rail=f"VDD_{index}", ai_channel=f"U2355A AI{index:02d}")
            for index in range(1, 13)]
        panel.set_values(config)
        assert "12 AI + 24 DIO + 2 counters (U2355A)" in \
            panel.lbl_capacity.text()
        assert panel.lbl_rails_caption.text() == "12 rails waveform-captured"
        # M188: instruments are read-only now - the U2355A flag is driven
        # by the config, not a node-04 checkbox
        config.instruments["u2355a"] = False
        panel.set_values(config)
        cap = capacity_components(config.instruments)
        assert (cap["ai"], cap["dio_u2355a"], cap["counters"]) == (0, 0, 0)
        assert "0 AI + 0 DIO + 0 counters (U2355A)" in \
            panel.lbl_capacity.text()
        assert panel.lbl_rails_caption.text() == \
            "0 waveform channels - U2355A disabled"
        assert "0 waveform channels" in \
            panel.tiles["rails"].lbl_sub.text()
    finally:
        panel.deleteLater()


# ---------------------------------------------------------------- the gate
def test_gate_fails_when_parsed_nets_have_no_allocation_rows(qapp):
    config = StationResource(check_run=True)
    config.parsed_power_nets = 16
    assert validate(config) == (
        False, "node 04 has no power allocation - node 02 parsed 16 nets")
    config.parsed_power_nets = 0
    config.parsed_clock_nets = 1
    assert validate(config) == (
        False, "node 04 has no clock allocation - node 02 parsed 1 clock net")
    config.parsed_clock_nets = 2
    assert validate(config) == (
        False,
        "node 04 has no clock allocation - node 02 parsed 2 clock nets")
    # allocated rows satisfy the gate again
    config.parsed_power_nets = 16
    config.parsed_clock_nets = 1
    config.power_rows = [PowerRow(net="VDD_3V3",
                                  channel="daqm908a_1:1")]
    config.clock_rows = [ClockRow(net="CLK_24M",
                                  resource="daqm907a:totalizer")]
    assert validate(config) == (True, "")
    # the panel surfaces the same first failing item
    panel = StationResourcePanel()
    try:
        panel.set_values(StationResource(check_run=True,
                                         parsed_power_nets=16))
        ok, text = panel.validate()
        assert ok is False
        assert "node 04 has no power allocation - node 02 parsed 16 nets" \
            in text
    finally:
        panel.deleteLater()


def test_gate_ignores_an_empty_parse(qapp):
    assert validate(StationResource(check_run=True)) == (True, "")
    wizard = YamlBuildWizard()
    try:
        _seed(wizard, [], [], equipment=_checked())
        panel = _panel(wizard)
        assert panel._config.parsed_power_nets == 0
        assert panel._config.parsed_clock_nets == 0
        assert panel.validate() == (True, "")
    finally:
        wizard.deleteLater()


# ------------------------------------------------------- 12-AI overflow label
def test_rail_overflow_is_labelled_with_the_ai_limit(qapp):
    wizard = YamlBuildWizard()
    try:
        _seed(wizard, REAL_POWER, REAL_CLOCK, equipment=_checked())
        panel = _panel(wizard)
        caption = "12 of 16 rails waveform-captured - U2355A AI limit"
        assert panel.lbl_rails_caption.text() == caption
        assert caption in panel.tiles["rails"].lbl_sub.text()
        rows = panel._config.rails.rows
        assert len(rows) == 16
        assert [row.ai_channel for row in rows[:12]] == \
            [f"U2355A AI{index:02d}" for index in range(1, 13)]
        for row in rows[12:]:
            assert row.ai_channel == ""
            # M208: node 04 assigns resources only - the overflow row
            # explains itself through the note, no Not tested flag
            assert row.note == "no U2355A AI channel (12 AI limit)"
        overflow = panel.rails_table.cellWidget(12, 2)
        assert overflow is not None and overflow.currentText() == ""
        assert overflow.toolTip() == "no U2355A AI channel (12 AI limit)"
        allocated = panel.rails_table.cellWidget(0, 2)
        assert allocated is not None and allocated.isEnabled()
        # export keeps every overflow row unallocated - no reuse, no dupes
        channels = [row.ai_channel for row in rows if row.ai_channel]
        assert len(channels) == len(set(channels)) == 12
        assert sum(1 for row in rows if not row.ai_channel) == 4
    finally:
        wizard.deleteLater()
