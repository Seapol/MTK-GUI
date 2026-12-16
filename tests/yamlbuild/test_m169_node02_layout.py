# -*- coding: utf-8 -*-
"""Node 02 layout: Power above Clock & GND, Other beside, arrow rail.

The 2026-12-08 direction replaced the old two-table grid with three
tables: Power (top-left), Clock & GND (bottom-left), Other (right).
These tests pin the splitter plan, the header plan and the compact
arrow rail that replaced the wide text buttons.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QFontMetrics  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.parse_nets_v2 import (  # noqa: E402
    CLOCK_GND_COLUMNS,
    NA,
    OTHER_COLUMNS,
    POWER_COLUMNS,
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
    """Owner's Route A shape: Power 7, Clock 1, GND 2, Other 60."""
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


def test_three_table_headers_are_never_clipped(qapp):
    panel = _panel(_owner_state())
    try:
        for table, columns in (
                (panel.table, POWER_COLUMNS),
                (panel.table_clock, CLOCK_GND_COLUMNS),
                (panel.table_other, OTHER_COLUMNS)):
            metrics = QFontMetrics(table.horizontalHeader().font())
            for index, column in enumerate(columns):
                assert table.columnWidth(index) >= \
                    metrics.horizontalAdvance(column) + 10, column
    finally:
        panel.deleteLater()


def test_node02_has_no_horizontal_scrollbar_at_default_width(qapp):
    panel = _panel(_owner_state())
    try:
        for table in (panel.table, panel.table_clock, panel.table_other):
            assert not table.horizontalScrollBar().isVisible(), \
                table.horizontalScrollBar().maximum()
    finally:
        panel.deleteLater()


def test_move_buttons_are_arrow_only_and_disabled_without_a_selection(qapp):
    panel = _panel(_owner_state())
    try:
        for button in (panel.btn_up, panel.btn_down):
            assert button.autoRaise() is False
            assert button.width() == 42
            assert button.height() == 34
            assert button.isEnabled() is False
            assert button.toolTip() in ("Move selected net up",
                                        "Move selected net down")
        assert panel.rail.objectName() == "moveRail"
        panel.table.setCurrentCell(0, 0)
        qapp.processEvents()
        assert panel.btn_up.isEnabled() is True
        assert panel.btn_down.isEnabled() is True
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
        assert not splitter.isCollapsible(0)
        assert not splitter.isCollapsible(2)
        before = panel._pane_left.width()
        sizes = splitter.sizes()
        splitter.setSizes([sizes[0] + 120, sizes[1],
                           max(360, sizes[2] - 120)])
        qapp.processEvents()
        assert panel._pane_left.width() > before
    finally:
        panel.deleteLater()


def test_empty_other_table_shows_an_explanation_line(qapp):
    state = V2ParseState(rows=[
        V2NetRow(name="VDD_1V8", category="Power", sub_type="power")])
    panel = _panel(state)
    try:
        # M254b: the empty table (frame + column headers) stays in place -
        # the explanation is one line under it instead of replacing it.
        assert panel.table_other.isVisibleTo(panel)
        assert panel.empty_other.isVisibleTo(panel)
        assert "other" in panel.empty_other.text().lower()
        assert panel.table.isVisibleTo(panel)
        assert not panel.empty_power.isVisibleTo(panel)
    finally:
        panel.deleteLater()


def test_unknown_values_render_as_dash_and_warning_rows(qapp):
    state = V2ParseState(rows=[
        V2NetRow(name="VDD_1V8", category="Power", sub_type="power",
                 test_point=NA, nominal=NA, confidence=NA,
                 warnings=["no test point (TP / CP)"]),
        V2NetRow(name="CLK_24M", category="SE Clock",
                 sub_type="clock_single", test_point="TP35.1",
                 nominal="24.000 kHz", confidence=NA),
    ])
    panel = _panel(state)
    try:
        # warning row: every item carries the pale-red background and
        # the net name gets the leading "!"
        item = panel.table.item(0, 0)
        assert item.text().startswith("!")
        assert item.background().color().name() == "#fdecea"
        nominal = panel.table.cellWidget(0, 3)
        assert nominal.value() == 0.0
        clock_point = panel.table_clock.cellWidget(0, 2)
        assert clock_point.currentText() == "TP35.1"
        clock_nominal = panel.table_clock.cellWidget(0, 3)
        assert clock_nominal.value() == pytest.approx(24.0)
    finally:
        panel.deleteLater()
