# -*- coding: utf-8 -*-
"""M169: node 02 wider window, unclipped headers, solid Move buttons.

The two tables sat in a fixed grid: headers were clipped at a 620 px
viewport (QHeaderView cannot elide), the right table still needed a
horizontal bar, the Move controls were flat auto-raised text, and ten
rows left ~500 px of dead frame.  These tests pin the splitter plan, the
column minimums, the bordered action rail and the empty/dash states.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QFontMetrics  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.parse_nets_v2 import (  # noqa: E402
    NA,
    V2_COLUMNS,
    V2NetRow,
    V2ParseState,
)
from mtkgui.gui.yamlbuild.parse_nets_v2_panel import (  # noqa: E402
    ParseNetsV2Panel,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _owner_state() -> V2ParseState:
    """The owner's Route A shape: Power 7, SE Clock 1, GND 2, Other 60."""
    rows = [V2NetRow(name=f"VDD_{index}", category="Power",
                     sub_type="power") for index in range(7)]
    rows.append(V2NetRow(name="CLK_24M", category="SE Clock",
                         sub_type="clock_single"))
    rows += [V2NetRow(name=f"GND_{index}", category="GND",
                      sub_type="gnd_ref") for index in range(2)]
    rows += [V2NetRow(name=f"GPIO_{index:02d}", category="Other",
                      sub_type="control_io") for index in range(60)]
    return V2ParseState(rows=rows)


def _panel(state=None,
           width: int = ParseNetsV2Panel.PREFERRED_DIALOG_SIZE[0],
           height: int = ParseNetsV2Panel.PREFERRED_DIALOG_SIZE[1]):
    panel = ParseNetsV2Panel()
    panel.resize(width, height)
    if state is not None:
        panel.set_state(state)
    panel.show()
    QApplication.processEvents()
    panel.layout().activate()
    panel._fit_columns()
    for _ in range(3):
        QApplication.processEvents()
    return panel


# ----------------------------------------------------------- column plan
def test_node02_headers_are_never_clipped(qapp):
    panel = _panel(_owner_state())
    try:
        for table in (panel.table, panel.table_other):
            metrics = QFontMetrics(table.horizontalHeader().font())
            for index, column in enumerate(V2_COLUMNS):
                assert table.columnWidth(index) >= \
                    metrics.horizontalAdvance(column) + 10, column
    finally:
        panel.deleteLater()


def test_node02_has_no_horizontal_scrollbar_at_default_width(qapp):
    panel = _panel(_owner_state())
    try:
        for table in (panel.table, panel.table_other):
            assert not table.horizontalScrollBar().isVisible(), \
                table.horizontalScrollBar().maximum()
    finally:
        panel.deleteLater()


# --------------------------------------------------------- action rail
def test_move_buttons_are_solid_and_disabled_without_a_selection(qapp):
    panel = _panel(_owner_state())
    try:
        for button in (panel.btn_up, panel.btn_down):
            assert button.autoRaise() is False
            assert button.minimumWidth() >= 128
            assert button.minimumHeight() >= 38
            assert button.isEnabled() is False
            assert button.toolTip() == "Select a row first"
        assert panel.rail.objectName() == "moveRail"
        assert "border: 1px solid #c7cdd6" in panel.rail.styleSheet()
        assert panel.lbl_selected.text() == "Selected: -"
        panel.table.setCurrentCell(0, 0)
        qapp.processEvents()
        assert panel.btn_up.isEnabled() is True
        assert panel.btn_down.isEnabled() is True
        assert panel.lbl_selected.text().startswith("Selected: ")
    finally:
        panel.deleteLater()


def test_splitter_allows_trading_width_between_tables(qapp):
    panel = _panel(_owner_state())
    try:
        splitter = panel.splitter
        assert splitter.count() == 3
        assert splitter.widget(0) is panel._pane_left
        assert splitter.widget(1) is panel.rail
        assert splitter.widget(2) is panel._pane_right
        assert panel.SPLITTER_STRETCH[0] == panel.SPLITTER_STRETCH[2]
        assert abs(panel._pane_left.width()
                   - panel._pane_right.width()) <= 4
        assert not splitter.isCollapsible(0)
        assert not splitter.isCollapsible(2)
        before = panel.table.width()
        sizes = splitter.sizes()
        splitter.setSizes([sizes[0] + 120, sizes[1],
                           max(360, sizes[2] - 120)])
        qapp.processEvents()
        assert panel.table.width() > before
        assert panel.table_other.width() < sizes[2]
    finally:
        panel.deleteLater()


# ------------------------------------------------------------ empty / dash
def test_empty_table_shows_an_explanation_line(qapp):
    state = V2ParseState(rows=[
        V2NetRow(name="VDD_1V8", category="Power", sub_type="power")])
    panel = _panel(state)
    try:
        assert panel.stack_right.currentWidget() is panel.empty_right
        assert "No unclassified nets" in panel.empty_right.text()
        assert panel.empty_right.isVisible()
        assert panel.stack_left.currentWidget() is panel.table
    finally:
        panel.deleteLater()


def test_unknown_values_render_as_dash_with_a_tooltip(qapp):
    state = V2ParseState(rows=[
        V2NetRow(name="VDD_1V8", category="Power", sub_type="power",
                 test_point=NA, nominal=NA, limits=NA, confidence=NA),
        V2NetRow(name="CLK_24M", category="SE Clock",
                 sub_type="clock_single", test_point="TP35.1",
                 nominal="24MHz", limits="", confidence=NA),
    ])
    panel = _panel(state)
    try:
        for column in (3, 4, 5, 6):
            item = panel.table.item(0, column)
            assert item.text() == "—", column
            assert "Not available" in item.toolTip()
        clock = panel.table.item(1, 3)
        assert clock.text() == "TP35.1"          # a known value stays
    finally:
        panel.deleteLater()
