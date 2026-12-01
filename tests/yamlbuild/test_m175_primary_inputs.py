# -*- coding: utf-8 -*-
"""M175 C1: node 02 declares Primary Input 1/2/3.

The owner's rule: the dropdown starts at ``n/a``, the algorithm may only
recommend, and the operator picks.  These tests pin the eighth column,
the exclusivity / status lines, the suggestion ranking and the
persistence across a re-parse and the new column plan.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QFontMetrics  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QComboBox,
)

from mtkgui.gui.yamlbuild.parse_nets_v2 import (  # noqa: E402
    PRIMARY_INPUT_CHOICES,
    V2_COLUMNS,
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


def _combo(panel, name: str) -> QComboBox | None:
    for table, rows in ((panel.table, panel._left_rows()),
                        (panel.table_other, panel._right_rows())):
        for index, row in enumerate(rows):
            if row.name == name:
                return table.cellWidget(index, 7)
    return None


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


# ------------------------------------------------------------- the column
def test_node02_shows_a_primary_input_dropdown_defaulting_to_na(
        qapp, net_result):
    panel = _panel(net_result)
    try:
        assert panel.table.columnCount() == 8
        assert panel.table.horizontalHeaderItem(7).text() == "Primary Input"
        combos = [panel.table.cellWidget(row, 7)
                  for row in range(panel.table.rowCount())]
        combos += [panel.table_other.cellWidget(row, 7)
                   for row in range(panel.table_other.rowCount())]
        assert combos and all(isinstance(box, QComboBox) for box in combos)
        for box in combos:
            assert box.currentText() == "n/a"
            assert [box.itemText(index) for index in range(box.count())] == \
                [label for label, _slot in PRIMARY_INPUT_CHOICES]
        assert all(row.primary_input == 0 for row in panel.state().rows)
        # the declaration exists on every route (category stays read-only)
        panel.load_route_b(str(WORKBOOK))
        assert panel.table.cellWidget(0, 7) is not None
        assert panel.table.cellWidget(0, 7).currentText() == "n/a"
    finally:
        panel.deleteLater()


def test_primary_input_slots_are_exclusive_and_report_the_move(
        qapp, net_result):
    panel = _panel(net_result)
    try:
        emitted: list[bool] = []
        panel.content_changed.connect(lambda: emitted.append(True))
        panel._on_primary("DC_5V_IN", 1)
        panel._on_primary("5V_SDA_PSW", 1)
        rows = {row.name: row for row in panel.state().rows}
        assert rows["DC_5V_IN"].primary_input == 0
        assert rows["5V_SDA_PSW"].primary_input == 1
        text = panel.lbl_primary.text()
        assert "Primary Input 1 moved from DC_5V_IN to 5V_SDA_PSW" in text
        assert "Primary Input 1: 5V_SDA_PSW" in text
        assert _combo(panel, "5V_SDA_PSW").currentText() == "Primary Input 1"
        assert _combo(panel, "DC_5V_IN").currentText() == "n/a"
        assert emitted
    finally:
        panel.deleteLater()


# ------------------------------------------------------------- suggestion
def test_suggestion_never_preselects_a_slot(qapp):
    wizard = _wizard(bom_file=str(BOM))
    try:
        panel = wizard._panels["parse_ict"]
        wizard._parse_route_a(panel, notify=False)
        assert panel._primary_suggestions
        assert "Primary inputs suggested:" in panel.lbl_primary.text()
        combos = [panel.table.cellWidget(row, 7)
                  for row in range(panel.table.rowCount())]
        combos += [panel.table_other.cellWidget(row, 7)
                   for row in range(panel.table_other.rowCount())]
        assert all(box.currentText() == "n/a" for box in combos)
        assert wizard.model.get_parsed_nets()["primary_inputs"] == {}
    finally:
        wizard.deleteLater()


def test_suggestion_ranks_the_three_inlets_from_the_bom(qapp, net_result):
    library, _report, _bom = load_bom_library(str(BOM))
    rows = collapse_route_a(net_result).rows
    suggestions = suggest_primary_inputs(rows, library)
    assert [(item["net"], item["slot"]) for item in suggestions] == [
        ("DC_5V_IN", 1), ("5V_SDA_PSW", 2), ("5V_USB0_OTG", 3)]
    assert suggestions[0]["reason"] == "fuse F1 + PWR PLUG J45"
    assert suggestions[1]["reason"].startswith(
        "USB-PD current-limited PWR SW U17")
    # no BOM -> no evidence -> no suggestion
    assert suggest_primary_inputs(rows, None) == []


# ----------------------------------------------------------- persistence
def test_primary_inputs_survive_a_reparse(qapp):
    wizard = _wizard()
    try:
        panel = wizard._panels["parse_ict"]
        wizard._parse_route_a(panel, notify=False)
        panel._on_primary("DC_5V_IN", 1)
        panel._on_primary("5V_SDA_PSW", 2)
        assert wizard.model.get_parsed_nets()["primary_inputs"] == {
            "1": "DC_5V_IN", "2": "5V_SDA_PSW"}
        wizard._parse_route_a(panel, notify=False)
        rows = {row.name: row for row in panel.state().rows}
        assert rows["DC_5V_IN"].primary_input == 1
        assert rows["5V_SDA_PSW"].primary_input == 2
        assert wizard.model.get_parsed_nets()["primary_inputs"] == {
            "1": "DC_5V_IN", "2": "5V_SDA_PSW"}
    finally:
        wizard.deleteLater()


# ----------------------------------------------------------- column plan
def test_column_plan_keeps_every_header_at_the_new_width(
        qapp, net_result):
    panel = _panel(net_result)
    try:
        panel.resize(1700, 900)
        panel.show()
        panel.layout().activate()
        for _ in range(3):
            qapp.processEvents()      # let the splitter + scroll bars settle
        panel._fit_columns()
        for _ in range(3):
            qapp.processEvents()      # the deferred fit runs on the timer
        panel._fit_columns()
        for table in (panel.table, panel.table_other):
            metrics = QFontMetrics(table.horizontalHeader().font())
            for index, column in enumerate(V2_COLUMNS):
                assert table.columnWidth(index) >= \
                    metrics.horizontalAdvance(column) + 10, (
                        column, table.columnWidth(index),
                        metrics.horizontalAdvance(column))
            assert table.horizontalScrollBar().maximum() == 0, (
                table.viewport().width(),
                table.horizontalHeader().length(),
                table.width(),
                [table.columnWidth(index)
                 for index in range(table.columnCount())])
    finally:
        panel.deleteLater()
