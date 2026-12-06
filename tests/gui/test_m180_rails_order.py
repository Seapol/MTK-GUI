# -*- coding: utf-8 -*-
"""M180: the rails up-sequence is the row order, moved with ▲▼."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    EquipmentConfig,
    RailRow,
    emit_equipment_config,
)
from mtkgui.gui.yamlbuild.equipment_panel import (  # noqa: E402
    EquipmentConfigPanel,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _rows(count: int = 3) -> list[RailRow]:
    return [RailRow(rail=f"VDD{i}", nominal_v=1.0 + i,
                    ai_channel=f"U2355A AI{i:02d}", order=99)
            for i in range(1, count + 1)]


def _panel(rows: list[RailRow] | None = None) -> EquipmentConfigPanel:
    panel = EquipmentConfigPanel()
    config = EquipmentConfig(check_run=True)
    config.rails.rows = list(rows or _rows())
    panel.set_values(config)
    return panel


def test_rails_table_has_no_order_column(qapp):
    panel = _panel()
    try:
        headers = [panel.rails_table.horizontalHeaderItem(col).text()
                   for col in range(panel.rails_table.columnCount())]
        assert "Order" not in headers
        assert headers[5] == "Move"
        assert headers == ["Rail", "Nominal (V)", "Min (V)", "Max (V)",
                           "AI channel (U2355A)", "Move", "Not tested"]
    finally:
        panel.deleteLater()


def test_move_up_swaps_rows_and_renumbers(qapp):
    panel = _panel()
    try:
        rows = panel._config.rails.rows
        first, second = rows[0], rows[1]
        panel._on_rail_move(1, -1)
        assert rows[0] is second and rows[1] is first
        assert [row.order for row in rows] == [1, 2, 3]
        assert "Moved VDD2 to position 1" in panel.lbl_rails_footer.text()
    finally:
        panel.deleteLater()


def test_move_up_is_disabled_on_the_first_row(qapp):
    panel = _panel()
    try:
        from PySide6.QtWidgets import QToolButton
        first = panel.rails_table.cellWidget(0, 5).findChildren(QToolButton)
        last = panel.rails_table.cellWidget(2, 5).findChildren(QToolButton)
        assert [button.text() for button in first] == ["▲", "▼"]
        assert first[0].isEnabled() is False
        assert first[1].isEnabled() is True
        assert last[0].isEnabled() is True
        assert last[1].isEnabled() is False
        assert first[0].minimumWidth() >= 24
    finally:
        panel.deleteLater()


def test_choosing_a_channel_does_not_change_the_position(qapp):
    panel = _panel()
    try:
        rows = panel._config.rails.rows
        orders = [row.order for row in rows]
        combo = panel.rails_table.cellWidget(0, 4)
        combo.setCurrentText("U2355A AI02")
        panel._on_rail_channel(0)
        assert [row.order for row in rows] == orders
        # the channels swap so no AI is used twice
        assert rows[0].ai_channel == "U2355A AI02"
        assert rows[1].ai_channel == "U2355A AI01"
    finally:
        panel.deleteLater()


def test_emit_keeps_order_equal_to_the_row_position(qapp):
    panel = _panel()
    try:
        panel._on_rail_move(2, -1)
        doc = emit_equipment_config(panel._config)
        rails = doc["channels"]["rails"]["rows"]
        assert [entry["order"] for entry in rails] == [1, 2, 3]
        assert [entry["rail"] for entry in rails] == ["VDD1", "VDD3", "VDD2"]
    finally:
        panel.deleteLater()


def test_old_yaml_order_is_ignored_and_renumbered_on_load(qapp):
    panel = EquipmentConfigPanel()
    try:
        config = EquipmentConfig()
        config.rails.rows = [
            RailRow(rail="VDD1", ai_channel="U2355A AI07", order=7),
            RailRow(rail="VDD2", ai_channel="U2355A AI01", order=1)]
        panel.set_values(config)
        panel.apply_parsed_nets({
            "route": "excel", "gate_ok": True,
            "power_nets": ["VDD1", "VDD2"],
            "clock_nets": [], "net_details": {}})
        assert [(row.rail, row.order) for row in config.rails.rows] == \
            [("VDD1", 1), ("VDD2", 2)]
        # the AI channel travels with its rail - the sequence does not
        assert config.rails.rows[0].ai_channel == "U2355A AI07"
        assert config.rails.rows[1].ai_channel == "U2355A AI01"
    finally:
        panel.deleteLater()
