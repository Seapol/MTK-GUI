# -*- coding: utf-8 -*-
"""M164: node 04 consumes node 02's parsed nets.

Node 04 used to show `0 NETS` / `0 CLOCKS` and an empty Rails table on a
fresh build: its `set_power_nets` / `set_clock_nets` setters had no
production caller.  These tests pin the hand-off, the deterministic
channel allocation and the re-parse / operator-channel rules.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.station_resource import (  # noqa: E402
    StationResource,
    PowerRow,
    RailRow,
)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

#: the real 96317 shape: 16 power nets + 1 SE clock
REAL_POWER = [f"VDD_RAIL_{index:02d}" for index in range(1, 17)]
REAL_CLOCK = ["CLK_24M"]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _seed(wizard, power, clock, equipment=None):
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


def _checked():
    """An equipment config whose instrument check already ran (the tile
    gate shows counts only after it - M131)."""
    config = StationResource()
    config.check_run = True
    return config


# --------------------------------------------------------------- on open
def test_node04_power_table_follows_node02_nets_on_open(qapp):
    wizard = YamlBuildWizard()
    try:
        _seed(wizard, ["VDD_3V3", "VDD_1V8"], ["CLK_24M"])
        panel = _panel(wizard)
        assert [r.net for r in panel._config.power_rows] == \
            ["VDD_3V3", "VDD_1V8"]
        assert panel.rgnd_table.rowCount() == 2
        assert [r.channel for r in panel._config.power_rows] == \
            ["daqm908a_1:1", "daqm908a_1:2"]
        assert panel.rgnd_table.item(0, 0).text() == "VDD_3V3"
        assert panel.rgnd_table.cellWidget(0, 3).currentText() == \
            "daqm908a_1:1"
    finally:
        wizard.deleteLater()


def test_node04_clock_table_follows_node02_nets_on_open(qapp):
    wizard = YamlBuildWizard()
    try:
        _seed(wizard, ["VDD_3V3"], ["CLK_24M"])
        panel = _panel(wizard)
        assert [r.net for r in panel._config.clock_rows] == ["CLK_24M"]
        assert panel.clock_table.rowCount() == 1
        assert panel._config.clock_rows[0].resource, \
            "a clock row must never reach the gate without a resource"
        assert panel.clock_table.item(0, 0).text() == "CLK_24M"
    finally:
        wizard.deleteLater()


# ------------------------------------------------------- rail allocation
def test_node04_rail_rows_get_unique_ai_channels_and_sequence_order(qapp):
    wizard = YamlBuildWizard()
    try:
        # 14 power nets: 12 fit the U2355A AI pool, 2 overflow
        nets = [f"VDD_{index:02d}" for index in range(1, 15)]
        _seed(wizard, nets, [])
        panel = _panel(wizard)
        rows = panel._config.rails.rows
        assert [r.rail for r in rows] == nets
        assert [r.order for r in rows] == list(range(1, 15))
        channels = [r.ai_channel for r in rows[:12]]
        assert channels == [f"U2355A AI{i:02d}" for i in range(1, 13)]
        assert len(set(channels)) == 12
        # overflow: no channel to give -> unallocated + note, never a dupe
        assert all(not r.ai_channel for r in rows[12:])
        assert all("12 AI limit" in r.note for r in rows[12:])
        assert panel.rails_table.rowCount() == 14
        assert panel.rails_table.cellWidget(0, 2).currentText() == \
            "U2355A AI01"
        assert panel.rails_table.cellWidget(0, 3) is not None
    finally:
        wizard.deleteLater()


def test_node04_tiles_report_the_parsed_counts(qapp):
    wizard = YamlBuildWizard()
    try:
        _seed(wizard, REAL_POWER, REAL_CLOCK, equipment=_checked())
        panel = _panel(wizard)
        assert panel.tiles["rgnd"].badge.text() == "16 NETS"
        assert panel.tiles["clock"].badge.text() == "1 CLOCKS"
        assert panel.tiles["rails"].badge.text() == "RECORD-ONLY"
        assert "16 rails" in panel.tiles["rails"].lbl_sub.text()
    finally:
        wizard.deleteLater()


# --------------------------------------------------------------- re-parse
def test_node04_reparse_replaces_rows_without_stale_entries(qapp):
    wizard = YamlBuildWizard()
    try:
        _seed(wizard, ["VDD_3V3", "VDD_1V8"], ["CLK_24M"],
              equipment=_checked())
        panel = _panel(wizard)
        assert panel.rgnd_table.rowCount() == 2
        # a second parse with another workbook: one net left, one new
        wizard.model.set_parsed_nets(
            {"route": "excel", "gate_ok": True, "gate_error": "",
             "power_nets": ["VDD_5V0"], "clock_nets": ["CLK_48M"],
             "gnd_nets": [], "other_nets": []})
        wizard._refresh_equipment_nets()
        assert [r.net for r in panel._config.power_rows] == ["VDD_5V0"]
        assert panel.rgnd_table.rowCount() == 1
        assert [r.net for r in panel._config.clock_rows] == ["CLK_48M"]
        assert [r.rail for r in panel._config.rails.rows] == ["VDD_5V0"]
        assert panel.rails_table.rowCount() == 1
        assert panel.tiles["rgnd"].badge.text() == "1 NETS"
    finally:
        wizard.deleteLater()


def test_node04_keeps_operator_channel_on_a_surviving_net(qapp):
    wizard = YamlBuildWizard()
    try:
        equipment = _checked()
        equipment.power_rows = [PowerRow(net="VDD_3V3",
                                         channel="daqm908a_2:7")]
        equipment.rails.rows = [RailRow(rail="VDD_3V3",
                                        ai_channel="U2355A AI09")]
        _seed(wizard, ["VDD_3V3", "VDD_1V8"], [], equipment=equipment)
        panel = _panel(wizard)
        channels = {r.net: r.channel for r in panel._config.power_rows}
        assert channels["VDD_3V3"] == "daqm908a_2:7"   # operator wins
        assert channels["VDD_1V8"] == "daqm908a_1:1"   # next free default
        rails = {r.rail: r.ai_channel for r in panel._config.rails.rows}
        assert rails["VDD_3V3"] == "U2355A AI09"
        assert rails["VDD_1V8"] == "U2355A AI01"
    finally:
        wizard.deleteLater()


def test_node04_real_96317_shape_16_power_1_clock_16_rails(qapp):
    """The owner's workbook shape: 16 power nets, 1 clock, 16 rails."""
    wizard = YamlBuildWizard()
    try:
        _seed(wizard, REAL_POWER, REAL_CLOCK, equipment=_checked())
        panel = _panel(wizard)
        assert len(panel._config.power_rows) == 16
        assert len(panel._config.clock_rows) == 1
        assert len(panel._config.rails.rows) == 16
        assert panel.rgnd_table.rowCount() == 16
        assert panel.clock_table.rowCount() == 1
        assert panel.rails_table.rowCount() == 16
        allocated = [r.ai_channel for r in panel._config.rails.rows
                     if r.ai_channel]
        assert len(allocated) == 12 and len(set(allocated)) == 12
        assert panel.tiles["rgnd"].badge.text() == "16 NETS"
        assert panel.tiles["clock"].badge.text() == "1 CLOCKS"
        assert "16 rails" in panel.tiles["rails"].lbl_sub.text()
    finally:
        wizard.deleteLater()
