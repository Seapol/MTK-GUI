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

from mtkgui.gui.yamlbuild.station_panel import (  # noqa: E402
    StationResourcePanel,
    PERIPHERAL_LABELS,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _panel(qapp) -> StationResourcePanel:
    panel = StationResourcePanel()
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


def test_peripheral_rows_show_all_three_entries(qapp):
    panel = _panel(qapp)
    # M207: the peripherals page now lives in the FCT pane - show the
    # panel at the node size after switching, otherwise the rows are
    # laid out inside a hidden page and report zero geometry
    panel._show_pane(2)
    panel.resize(1408, 876)
    panel.show()
    qapp.processEvents()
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
        ]
        spacing = labels[0].fontMetrics().lineSpacing()
        for label, state in zip(labels, states):
            # isVisibleTo: the full suite may have another test's window
            # in front, which must not turn this into a flaky failure
            assert label.isVisibleTo(panel) and state.isVisibleTo(panel)
            # one-line labels are correct here; what must never happen is a
            # label squeezed below the height its own text asks for.
            assert label.height() >= label.sizeHint().height()
            assert state.text() == "off"
        # rows never overlap: compare each row with the next one
        for top, below in zip(labels, labels[1:]):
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
