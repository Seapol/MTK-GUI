# -*- coding: utf-8 -*-
"""Node 02 category columns: Clock & GND Class must stay readable.

The 2026-12-08 direction dropped the editable Category combo from the
Power table; the Clock & GND table keeps a read-only ``Class`` column
(``SE Clock`` is the longest value).
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QFontMetrics  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.parse_nets_v2 import (  # noqa: E402
    CLOCK_GND_COLUMNS,
    V2NetRow,
    V2ParseState,
)
from mtkgui.gui.yamlbuild.parse_nets_v2_panel import (  # noqa: E402
    ParseNetsV2Panel,
)

PANEL_WIDTH = ParseNetsV2Panel.PREFERRED_DIALOG_SIZE[0]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _state() -> V2ParseState:
    return V2ParseState(rows=[
        V2NetRow(name="VDD_1V8", category="Power", sub_type="1V8"),
        V2NetRow(name="CLK_24M", category="SE Clock",
                 sub_type="clock_single"),
        V2NetRow(name="GND", category="GND", sub_type="ground"),
        V2NetRow(name="GPIO0", category="Other", sub_type="signal"),
    ])


def _panel(qapp) -> ParseNetsV2Panel:
    panel = ParseNetsV2Panel()
    panel.resize(PANEL_WIDTH, 700)
    panel.set_state(_state())
    panel.show()
    panel.layout().activate()
    qapp.processEvents()
    panel._fit_columns()
    for _ in range(3):
        qapp.processEvents()
    return panel


def test_class_column_fits_the_longest_value(qapp):
    panel = _panel(qapp)
    try:
        table = panel.table_clock
        metrics = QFontMetrics(table.horizontalHeader().font())
        width = table.columnWidth(CLOCK_GND_COLUMNS.index("Class"))
        assert width >= metrics.horizontalAdvance("SE Clock") + 10
        item = table.item(0, CLOCK_GND_COLUMNS.index("Class"))
        assert item.text() in ("SE Clock", "GND")
        assert panel.table.cellWidget(0, 1) is None  # no category combo
    finally:
        panel.deleteLater()


def test_columns_end_flush_with_no_horizontal_bar(qapp):
    panel = _panel(qapp)
    try:
        for table in (panel.table, panel.table_clock, panel.table_other):
            viewport = table.viewport().width()
            total = sum(table.columnWidth(column)
                        for column in range(table.columnCount()))
            assert total == viewport, (
                f"columns sum to {total} px inside a {viewport} px viewport")
            assert not table.horizontalScrollBar().isVisible()
    finally:
        panel.deleteLater()
