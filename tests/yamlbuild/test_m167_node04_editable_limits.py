# -*- coding: utf-8 -*-
"""M167: node 04 limits / channel / resource are editable and seeded.

Every node-04 table used to be frozen and opened with zeros: the parser's
test point / nominal were dropped, the R-GND minimum was the dataclass
default for every net and the two channel spellings disagreed.  These
tests pin the editable cells, the commit-time rules, the real seed values
and the persistence across a re-parse.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractItemView,
    QApplication,
)

from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    EquipmentConfig,
    RailRow,
)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

#: the owner's 96317 shape: 16 power nets, 1 clock, 12 AI channels
REAL_POWER = (["DC_5V_IN", "VDD_3V3", "VDDN", "PMIC_LDO3_1V2_OUT",
               "VDD1", "VDD2"]
              + [f"VDD_RAIL_{index:02d}" for index in range(1, 11)])
REAL_CLOCK = ["CLK_32K"]
_ERROR = QColor("#fdecea")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _parse(power=None) -> dict:
    power = list(power or REAL_POWER)
    details = {net: {"test_point": f"TP{index}.1", "nominal": "",
                     "limits": "> 10" if net == "DC_5V_IN" else ""}
               for index, net in enumerate(power, start=1)}
    details["CLK_32K"] = {"test_point": "TP20.1", "nominal": "32kHz",
                          "limits": ""}
    return {"route": "excel", "gate_ok": True, "gate_error": "",
            "power_nets": power, "clock_nets": list(REAL_CLOCK),
            "gnd_nets": [], "other_nets": [], "net_details": details}


def _wizard() -> YamlBuildWizard:
    wizard = YamlBuildWizard()
    config = EquipmentConfig()
    config.check_run = True
    wizard.model.set_equipment_config(config)
    wizard.model.set_parsed_nets(_parse())
    wizard.goto("equipment")
    return wizard


def _open(wizard) -> object:
    return wizard._panels["equipment"]


def _index(panel, net: str) -> int:
    return next(i for i, row in enumerate(panel._config.power_rows)
                if row.net == net)


# ------------------------------------------------------------ editable cells
def test_rgnd_cells_are_editable_and_commit_to_the_model(qapp):
    wizard = _wizard()
    try:
        panel = _open(wizard)
        table = panel.rgnd_table
        assert table.editTriggers() != \
            QAbstractItemView.EditTrigger.NoEditTriggers
        assert not (table.item(0, 0).flags() & Qt.ItemFlag.ItemIsEditable)
        for col in (1, 2, 3, 4, 5):
            assert table.item(0, col).flags() & \
                Qt.ItemFlag.ItemIsEditable, col
        combo = table.cellWidget(0, 6)
        assert combo is not None and combo.isEditable()
        assert table.cellWidget(0, 7) is not None       # Not tested
        table.item(0, 1).setText("TP9.9")
        row = panel._config.power_rows[0]
        assert row.tp == "TP9.9"
        assert wizard.model.get_equipment_config().power_rows[0].tp \
            == "TP9.9"
        assert "Saved" in panel.lbl_rgnd_footer.text()
    finally:
        wizard.deleteLater()


def test_power_row_rejects_a_min_outside_the_nominal_band(qapp):
    wizard = _wizard()
    try:
        panel = _open(wizard)
        index = _index(panel, "VDD_3V3")
        row = panel._config.power_rows[index]
        stored = (row.min_v, row.max_v)
        item = panel.rgnd_table.item(index, 4)
        item.setText("1.000")
        assert (row.min_v, row.max_v) == stored
        assert item.background().color() == _ERROR
        assert "outside the" in panel.lbl_rgnd_footer.text()
        model_row = wizard.model.get_equipment_config().power_rows[index]
        assert model_row.min_v == stored[0]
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
        combo = panel.rgnd_table.cellWidget(index, 6)
        combo.setEditText("U2355A AI01")
        panel._on_power_channel(index)
        assert row.channel == old
        assert "already used" in panel.lbl_rgnd_footer.text()
        # a second power net on the same DAQM908A point is refused too
        other = panel._config.power_rows[1]
        combo = panel.rgnd_table.cellWidget(1, 6)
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
        combo = panel.clock_table.cellWidget(0, 5)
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
        assert panel.clock_table.cellWidget(0, 5).currentText() == \
            "u2355a:counter"
        # above 6 MHz is refused with the named reason
        old = row.nominal_hz
        panel.clock_table.item(0, 2).setText("7000")
        assert row.nominal_hz == old
        assert "> 6 MHz is not measurable on this rack" in \
            panel.lbl_clock_footer.text()
    finally:
        wizard.deleteLater()


def test_rail_order_and_ai_channel_stay_in_step(qapp):
    wizard = _wizard()
    try:
        panel = _open(wizard)
        rows = panel._config.rails.rows
        for index, row in enumerate(rows[:12]):
            assert row.order == index + 1
            assert row.ai_channel == f"U2355A AI{index + 1:02d}"
        assert [row.order for row in rows[12:]] == list(range(13, 17))
        assert all(not row.ai_channel for row in rows[12:])
        # moving the first rail to order 3 swaps the holder into slot 1
        panel._on_rail_order(0, 3)
        assert rows[0].order == 3
        assert rows[0].ai_channel == "U2355A AI03"
        assert rows[2].order == 1
        assert rows[2].ai_channel == "U2355A AI01"
        orders = [row.order for row in rows]
        assert len(set(orders)) == len(orders)
        channels = [row.ai_channel for row in rows if row.ai_channel]
        assert len(set(channels)) == len(channels) == 12
        assert "Saved" in panel.lbl_rails_footer.text()
    finally:
        wizard.deleteLater()


# ---------------------------------------------------------------- the seed
def test_seed_fills_test_point_nominal_and_window_from_the_parse(qapp):
    wizard = _wizard()
    try:
        panel = _open(wizard)
        index = _index(panel, "DC_5V_IN")
        row = panel._config.power_rows[index]
        assert row.nominal_v == pytest.approx(5.0)
        assert row.min_v == pytest.approx(4.995)
        assert row.max_v == pytest.approx(5.005)
        assert row.tp == "TP1.1"
        # M173: the workbook expectation is evidence; the threshold comes
        # from the rail (5.0 V / 3.0 A -> 1.67 Ω)
        assert row.impedance_expect == pytest.approx(10.0)
        assert row.r_gnd_min_ohm == pytest.approx(1.67)
        table = panel.rgnd_table
        assert table.item(index, 3).text() == "5.0"
        assert table.item(index, 4).text() == "4.995"
        assert table.item(index, 5).text() == "5.005"
        assert table.item(index, 2).toolTip() == \
            "5.0 V / 3.0 A -> 1.67 Ω"
        # every power row carries a test point (the 96317 assertion)
        assert all(row.tp for row in panel._config.power_rows)
        # a name without a voltage is TBD, never a fake zero
        no_nominal = _index(panel, "VDDN")
        assert panel._config.power_rows[no_nominal].nominal_v == 0
        assert "VDDN" in panel.lbl_rgnd_footer.text()
        assert table.item(no_nominal, 3).toolTip() == "nominal (TBD)"
        # rails follow the same seed: nominal + +/-0.1 % window
        rail = next(r for r in panel._config.rails.rows
                    if r.rail == "DC_5V_IN")
        assert rail.nominal_v == pytest.approx(5.0)
        assert rail.min_v == pytest.approx(4.995)
        assert rail.max_v == pytest.approx(5.005)
        assert rail.order == 1 and rail.ai_channel == "U2355A AI01"
        # clock nominal / resource / window from the name + ppm
        clock = panel._config.clock_rows[0]
        assert clock.tp == "TP20.1"
        assert clock.nominal_hz == pytest.approx(32e3)
        assert clock.min_hz == pytest.approx(32e3 * (1 - 50e-6))
        assert clock.max_hz == pytest.approx(32e3 * (1 + 50e-6))
        assert clock.resource == "daqm907a:totalizer"
        assert panel.clock_table.item(0, 2).text() == "32.0"
    finally:
        wizard.deleteLater()


def test_operator_edit_survives_a_reparse(qapp):
    wizard = _wizard()
    try:
        panel = _open(wizard)
        index = _index(panel, "VDD_3V3")
        panel.rgnd_table.item(index, 1).setText("TP99.9")
        panel.rgnd_table.item(index, 3).setText("3.25")
        row = panel._config.power_rows[index]
        assert row.tp == "TP99.9"
        assert row.nominal_v == pytest.approx(3.25)
        # M173: the window is recomputed from the rounded nominal
        assert row.min_v == pytest.approx(3.247)
        # a re-parse with the same net keeps the operator's values
        wizard.model.set_parsed_nets(_parse())
        wizard._refresh_equipment_nets()
        rows = {r.net: r for r in panel._config.power_rows}
        assert rows["VDD_3V3"].tp == "TP99.9"
        assert rows["VDD_3V3"].nominal_v == pytest.approx(3.25)
        assert rows["VDD_3V3"].min_v == pytest.approx(3.247)
        # a pre-M167 saved channel/order mismatch is normalised on open
        config = wizard.model.get_equipment_config()
        config.rails.rows = [RailRow(rail="DC_5V_IN",
                                     ai_channel="U2355A AI07", order=1)]
        wizard.model.set_equipment_config(config)
        wizard._refresh_equipment_nets()
        rails = {r.rail: r for r in panel._config.rails.rows}
        assert rails["DC_5V_IN"].order == 7
        assert rails["DC_5V_IN"].ai_channel == "U2355A AI07"
    finally:
        wizard.deleteLater()
