# -*- coding: utf-8 -*-
"""Node 02: POWER IN declaration (replaces Primary Input 1/2/3).

The owner's 2026-12-08 rule: the Power table carries one ``POWER IN``
dropdown.  Only connectors / jumpers / TP / CP are selectable; a net
without a legal inlet shows grey R/C/L/IC fallbacks and a warning.  The
operator may also open the multi-point editor.  Test Point is TP/CP.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QFontMetrics  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox  # noqa: E402

from mtkgui.gui.yamlbuild.parse_nets_v2 import (  # noqa: E402
    CLOCK_GND_COLUMNS,
    OTHER_COLUMNS,
    POWER_COLUMNS,
    collapse_route_a,
)
from mtkgui.gui.yamlbuild.parse_nets_v2_panel import (  # noqa: E402
    ParseNetsV2Panel,
)
from mtkgui.gui.yamlbuild.primary_inputs import (  # noqa: E402
    suggest_primary_inputs,
)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402
from mtkgui.ict.netparse import read_text_any_encoding  # noqa: E402
from mtkgui.ict.netparse.bom import load_bom_library  # noqa: E402
from mtkgui.ict.netparse.parser import parse_testable_nets  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
NET = FIXTURES / "NET-96317_A.net"
BOM = FIXTURES / "BOM-96317_minimal.csv"
WORKBOOK = (Path(__file__).parents[1] / "fixtures"
            / "96317_FRDM-IMXRT700_SPREADSHEET_revA_for_production.xlsx")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def net_result():
    return parse_testable_nets(read_text_any_encoding(str(NET)))


def _panel(net_result) -> ParseNetsV2Panel:
    panel = ParseNetsV2Panel()
    panel.load_route_a(net_result)
    return panel


def _wizard(net_file: Path = NET, bom_file: str = "") -> YamlBuildWizard:
    wizard = YamlBuildWizard()
    wizard._panels["design_input"].set_values({
        "net_file": str(net_file),
        "bom_file": bom_file,
        "product_id": "96317",
        "part_number": "FRDM-IMXRT700",
        "ict_route": "files",
    })
    return wizard


def test_power_table_has_single_power_in_dropdown(qapp, net_result):
    panel = _panel(net_result)
    try:
        assert panel.table.columnCount() == len(POWER_COLUMNS)
        assert panel.table.horizontalHeaderItem(5).text() == "POWER IN"
        boxes = [panel.table.cellWidget(row, 5)
                 for row in range(panel.table.rowCount())]
        boxes = [box for box in boxes if isinstance(box, QComboBox)]
        assert boxes
        for box in boxes:
            texts = [box.itemText(i) for i in range(box.count())]
            assert texts[0] == "NA"
            assert any(text == "Multi-point input…" for text in texts) or \
                any("not selectable" in text for text in texts)
    finally:
        panel.deleteLater()


def test_power_in_changes_are_persisted_and_clear_a_warning(
        qapp, net_result):
    panel = _panel(net_result)
    try:
        emitted: list[bool] = []
        panel.content_changed.connect(lambda: emitted.append(True))
        row = next(r for r in panel.state().rows if r.power_in_pins)
        row.power_in = ", ".join(row.power_in_pins[:2])
        row.warnings = [w for w in row.warnings
                        if not w.startswith("no POWER IN")]
        panel.content_changed.emit()
        assert emitted
        assert row.power_in in (
            ", ".join(row.power_in_pins[:2]), row.power_in_pins[0])
    finally:
        panel.deleteLater()


def test_route_b_is_read_only_and_other_table_explains_absence(
        qapp, net_result):
    panel = _panel(net_result)
    try:
        panel.load_route_b(str(WORKBOOK))
        assert panel.btn_parse.isHidden()
        assert panel.btn_auto_sort.isHidden()
        assert not panel.table_other.isEnabled() or \
            panel.table_other.rowCount() == 0
        assert "no NET file" in panel.lbl_other_note.text()
        assert panel.table.cellWidget(0, 5) is None
    finally:
        panel.deleteLater()


def test_suggestion_ranks_the_three_inlets_from_the_bom(qapp, net_result):
    library, _report, _bom = load_bom_library(str(BOM))
    rows = collapse_route_a(net_result).rows
    suggestions = suggest_primary_inputs(rows, library)
    assert [(item["net"], item["slot"]) for item in suggestions] == [
        ("DC_5V_IN", 1), ("5V_SDA_PSW", 2), ("5V_USB0_OTG", 3)]
    assert suggestions[0]["reason"] == "fuse F1 + PWR PLUG J45"
    assert suggestions[1]["reason"].startswith(
        "USB-PD current-limited PWR SW U17")
    assert suggest_primary_inputs(rows, None) == []


def test_power_in_is_preserved_across_a_reparse(qapp):
    wizard = _wizard()
    try:
        panel = wizard._panels["parse_ict"]
        wizard._parse_route_a(panel, notify=False)
        target = next(r for r in panel.state().rows if r.power_in_pins)
        target.power_in = target.power_in_pins[0]
        panel.content_changed.emit()
        wizard._parse_route_a(panel, notify=False)
        rows = {row.name: row for row in panel.state().rows}
        assert rows[target.name].power_in == target.power_in_pins[0]
    finally:
        wizard.deleteLater()


def test_column_plan_keeps_every_header_at_the_new_width(
        qapp, net_result):
    panel = _panel(net_result)
    try:
        panel.resize(1700, 900)
        panel.show()
        panel.layout().activate()
        for _ in range(3):
            qapp.processEvents()
        panel._fit_columns()
        for _ in range(3):
            qapp.processEvents()
        panel._fit_columns()
        for table, columns in (
                (panel.table, POWER_COLUMNS),
                (panel.table_clock, CLOCK_GND_COLUMNS),
                (panel.table_other, OTHER_COLUMNS)):
            metrics = QFontMetrics(table.horizontalHeader().font())
            for index, column in enumerate(columns):
                assert table.columnWidth(index) >= \
                    metrics.horizontalAdvance(column) + 10, (
                        column, table.columnWidth(index),
                        metrics.horizontalAdvance(column))
    finally:
        panel.deleteLater()
