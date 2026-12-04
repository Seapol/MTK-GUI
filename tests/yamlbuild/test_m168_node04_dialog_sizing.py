# -*- coding: utf-8 -*-
"""M168 -> M188: node 04 pages are hosted inline, never clipped.

M168 originally sized seven per-module dialogs from the built layout.
M188 replaced the launcher with one fixed single-screen grid, so the pages
now reach the node through the inline host (cards / tabs / folded bars).
The retained property is the same: every page's content stays visible and
the peripheral rows are never squeezed below their own minimum.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QTableWidget,
)

from mtkgui.gui.yamlbuild.equipment_panel import (  # noqa: E402
    EquipmentConfigPanel,
    PERIPHERAL_LABELS,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _panel(qapp) -> EquipmentConfigPanel:
    panel = EquipmentConfigPanel()
    panel.apply_parsed_nets({
        "route": "excel", "gate_ok": True, "gate_error": "",
        "power_nets": [f"VDD_{i}" for i in range(1, 17)],
        "clock_nets": ["CLK_24M"],
        "gnd_nets": [], "other_nets": [],
    })
    panel.show()
    qapp.processEvents()
    return panel


def test_ict_tabs_host_the_three_tables(qapp):
    panel = _panel(qapp)
    try:
        assert panel.ict_tabs.count() == 3
        for attr in ("rgnd_table", "clock_table", "rails_table"):
            table = getattr(panel, attr)
            assert isinstance(table, QTableWidget), attr
            assert table.rowCount() > 0, attr
    finally:
        panel.deleteLater()


def test_peripheral_rows_show_all_four_entries(qapp):
    panel = _panel(qapp)
    try:
        panel.networking_bar.header.setChecked(True)
        qapp.processEvents()
        labels = [panel.periph_labels[key]
                  for key, _label in PERIPHERAL_LABELS]
        states = [panel.periph_states[key]
                  for key, _label in PERIPHERAL_LABELS]
        assert [label.text() for label in labels] == [
            "Wi-Fi (Host PC Wi-Fi adapter)",
            "Bluetooth (Host PC Bluetooth adapter)",
            "Router (bench router)",
            "DUT serial console (USB on Host PC)",
        ]
        spacing = labels[0].fontMetrics().lineSpacing()
        for label, state in zip(labels, states):
            assert label.isVisible() and state.isVisible()
            assert label.height() >= 2 * spacing
            assert state.text() == "off"
        # rows never overlap: compare row 0 with row 1 in the same column
        for index in (0, 1):
            top = labels[index]
            below = labels[index + 2]
            y_top = top.mapTo(panel, QPoint(0, 0)).y()
            y_below = below.mapTo(panel, QPoint(0, 0)).y()
            assert y_top + top.height() <= y_below
    finally:
        panel.deleteLater()


def test_tables_scroll_inside_the_ict_card(qapp):
    panel = _panel(qapp)
    try:
        for attr in ("rgnd_table", "clock_table", "rails_table"):
            table = getattr(panel, attr)
            # the table is hosted inside the 354 px ICT card, never an
            # inline full-height dump of every row
            assert table.height() <= panel.ict_card.height()
    finally:
        panel.deleteLater()
