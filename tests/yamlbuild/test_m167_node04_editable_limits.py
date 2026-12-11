# -*- coding: utf-8 -*-
"""M197: node 04 edits resources, never test limits.

Node 04 used to own the R-GND / voltage / clock windows and the rail
window.  M197 moves every limit to node 05; node 04 keeps only the
nominal facts, the channel/resource assignment and the table editing
rules.  These tests pin that split on the real 96317 shape.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractItemView,
    QApplication,
)

from mtkgui.gui.yamlbuild.station_resource import (  # noqa: E402
    StationResource,
    RailRow,
)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

#: the owner's 96317 shape: 16 power nets, 1 clock, 12 AI channels
REAL_POWER = (["DC_5V_IN", "VDD_3V3", "VDDN", "PMIC_LDO3_1V2_OUT",
               "VDD1", "VDD2"]
              + [f"VDD_RAIL_{index:02d}" for index in range(1, 11)])
REAL_CLOCK = ["CLK_32K"]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _parse(power=None) -> dict:
    power = list(power or REAL_POWER)
    details = {net: {"test_point": f"TP{index}.1", "nominal": ""}
               for index, net in enumerate(power, start=1)}
    details["CLK_32K"] = {"test_point": "TP20.1", "nominal": "32kHz"}
    return {"route": "excel", "gate_ok": True, "gate_error": "",
            "power_nets": power, "clock_nets": list(REAL_CLOCK),
            "gnd_nets": [], "other_nets": [], "net_details": details}


def _wizard() -> YamlBuildWizard:
    wizard = YamlBuildWizard()
    config = StationResource()
    config.check_run = True
    wizard.model.set_station_resource(config)
    wizard.model.set_parsed_nets(_parse())
    wizard.goto("equipment")
    return wizard


def _open(wizard) -> object:
    return wizard._panels["equipment"]


def _index(panel, net: str) -> int:
    return next(i for i, row in enumerate(panel._config.power_rows)
                if row.net == net)


# ------------------------------------------------------------ editable cells
def test_power_cells_are_editable_and_commit_to_the_model(qapp):
    wizard = _wizard()
    try:
        panel = _open(wizard)
        table = panel.rgnd_table
        assert table.editTriggers() != \
            QAbstractItemView.EditTrigger.NoEditTriggers
        assert not (table.item(0, 0).flags() & Qt.ItemFlag.ItemIsEditable)
        for col in (1, 2):
            assert table.item(0, col).flags() & \
                Qt.ItemFlag.ItemIsEditable, col
        combo = table.cellWidget(0, 3)
        assert combo is not None and combo.isEditable()
        # M208: node 04 allocates resources only - no Not tested cell
        assert table.cellWidget(0, 4) is None
        table.item(0, 1).setText("TP9.9")
        row = panel._config.power_rows[0]
        assert row.tp == "TP9.9"
        assert wizard.model.get_station_resource().power_rows[0].tp \
            == "TP9.9"
        assert "Saved" in panel.lbl_rgnd_footer.text()
    finally:
        wizard.deleteLater()


def test_power_table_has_no_limit_columns(qapp):
    wizard = _wizard()
    try:
        panel = _open(wizard)
        headers = [panel.rgnd_table.horizontalHeaderItem(index).text()
                   for index in range(panel.rgnd_table.columnCount())]
        assert headers == ["Net", "Test Point", "Nominal (V)", "Channel"]
        assert "Min" not in " ".join(headers)
    finally:
        wizard.deleteLater()


def test_duplicate_channel_across_power_and_rail_tables_is_rejected(qapp):
    wizard = _wizard()
    try:
        panel = _open(wizard)
        index = _index(panel, "DC_5V_IN")
        row = panel._config.power_rows[index]
        rail = panel._config.rails.rows[0]
        assert rail.ai_channel == "U2355A AI01"
        old = row.channel
        combo = panel.rgnd_table.cellWidget(index, 3)
        combo.setEditText("U2355A AI01")
        panel._on_power_channel(index)
        assert row.channel == old
        assert "already used" in panel.lbl_rgnd_footer.text()
        # a second power net on the same DAQM908A point is refused too
        other = panel._config.power_rows[1]
        combo = panel.rgnd_table.cellWidget(1, 3)
        combo.setEditText(other.channel)
        panel._on_power_channel(1)
        assert "already used" in panel.lbl_rgnd_footer.text()
    finally:
        wizard.deleteLater()


def test_clock_resource_keeps_its_colon_and_follows_the_frequency_rule(qapp):
    wizard = _wizard()
    try:
        panel = _open(wizard)
        row = panel._config.clock_rows[0]
        assert row.resource == "daqm907a:totalizer"
        combo = panel.clock_table.cellWidget(0, 3)
        assert "daqm907a:totalizer" in [
            combo.itemText(i) for i in range(combo.count())]
        assert "u2355a:counter" in [
            combo.itemText(i) for i in range(combo.count())]
        assert combo.currentText() == "daqm907a:totalizer"
        assert panel.clock_table.item(0, 2).text() == "32.0"
        # 1 MHz -> the U2355A counter, colon intact
        panel.clock_table.item(0, 2).setText("1000")
        assert row.nominal_hz == pytest.approx(1e6)
        assert row.resource == "u2355a:counter"
        assert panel.clock_table.cellWidget(0, 3).currentText() == \
            "u2355a:counter"
        # M213: above 6 MHz stays a legal Clock row - the resource turns
        # into "out of range" and no channel is taken
        panel.clock_table.item(0, 2).setText("7000")
        assert row.nominal_hz == pytest.approx(7e6)
        assert row.resource == "out of range"
        assert panel.clock_table.cellWidget(0, 3).currentText() == \
            "out of range"
    finally:
        wizard.deleteLater()


def test_clock_table_has_no_limit_columns(qapp):
    wizard = _wizard()
    try:
        panel = _open(wizard)
        headers = [panel.clock_table.horizontalHeaderItem(index).text()
                   for index in range(panel.clock_table.columnCount())]
        assert headers == ["Net", "Test Point", "Nominal (kHz)",
                           "Resource"]
    finally:
        wizard.deleteLater()


def test_rail_row_position_is_the_sequence(qapp):
    wizard = _wizard()
    try:
        panel = _open(wizard)
        rows = panel._config.rails.rows
        for index, row in enumerate(rows[:12]):
            assert row.order == index + 1
            assert row.ai_channel == f"U2355A AI{index + 1:02d}"
        assert [row.order for row in rows[12:]] == list(range(13, 17))
        assert all(not row.ai_channel for row in rows[12:])
        # M180: moving the first rail down swaps the rows; the AI
        # channels travel with their rails and the positions renumber
        first, second = rows[0], rows[1]
        panel._on_rail_move(0, 1)
        assert rows[0] is second and rows[1] is first
        assert [row.order for row in rows] == list(range(1, len(rows) + 1))
        assert first.ai_channel == "U2355A AI01"
        assert second.ai_channel == "U2355A AI02"
        assert "Moved" in panel.lbl_rails_footer.text()
    finally:
        wizard.deleteLater()


# ---------------------------------------------------------------- the seed
def test_seed_fills_test_point_and_nominal_without_limits(qapp):
    wizard = _wizard()
    try:
        panel = _open(wizard)
        index = _index(panel, "DC_5V_IN")
        row = panel._config.power_rows[index]
        assert row.nominal_v == pytest.approx(5.0)
        assert row.tp == "TP1.1"
        # M198: node 04 carries no impedance or voltage limit fields
        assert not hasattr(row, "impedance_expect")
        assert not hasattr(row, "r_gnd_min_ohm")
        assert not hasattr(row, "min_v")
        assert not hasattr(row, "max_v")
        table = panel.rgnd_table
        assert table.item(index, 2).text() == "5.0"
        assert table.item(index, 2).toolTip() == ""
        # every power row carries a test point (the 96317 assertion)
        assert all(row.tp for row in panel._config.power_rows)
        # a name without a voltage is TBD, never a fake zero
        no_nominal = _index(panel, "VDDN")
        assert panel._config.power_rows[no_nominal].nominal_v == 0
        # rails keep nominal only; no 04 window
        rail = next(r for r in panel._config.rails.rows
                    if r.rail == "DC_5V_IN")
        assert rail.nominal_v == pytest.approx(5.0)
        assert not hasattr(rail, "min_v")
        assert not hasattr(rail, "max_v")
        assert rail.order == 1 and rail.ai_channel == "U2355A AI01"
        # clock keeps nominal / resource; no 04 ppm window
        clock = panel._config.clock_rows[0]
        assert clock.tp == "TP20.1"
        assert clock.nominal_hz == pytest.approx(32e3)
        assert not hasattr(clock, "ppm")
        assert not hasattr(clock, "min_hz")
        assert not hasattr(clock, "max_hz")
        assert clock.resource == "daqm907a:totalizer"
    finally:
        wizard.deleteLater()


def test_operator_edit_survives_a_reparse(qapp):
    wizard = _wizard()
    try:
        panel = _open(wizard)
        index = _index(panel, "VDD_3V3")
        panel.rgnd_table.item(index, 1).setText("TP99.9")
        panel.rgnd_table.item(index, 2).setText("3.25")
        row = panel._config.power_rows[index]
        assert row.tp == "TP99.9"
        assert row.nominal_v == pytest.approx(3.25)
        # a re-parse with the same net keeps the operator's values
        wizard.model.set_parsed_nets(_parse())
        wizard._refresh_equipment_nets()
        rows = {r.net: r for r in panel._config.power_rows}
        assert rows["VDD_3V3"].tp == "TP99.9"
        assert rows["VDD_3V3"].nominal_v == pytest.approx(3.25)
        # an old saved order is ignored: the row position is the sequence
        # (M180), the AI channel stays with its rail
        config = wizard.model.get_station_resource()
        config.rails.rows = [RailRow(rail="DC_5V_IN",
                                     ai_channel="U2355A AI07", order=7)]
        wizard.model.set_station_resource(config)
        wizard._refresh_equipment_nets()
        rails = {r.rail: r for r in panel._config.rails.rows}
        assert rails["DC_5V_IN"].order == 1
        assert rails["DC_5V_IN"].ai_channel == "U2355A AI07"
    finally:
        wizard.deleteLater()
