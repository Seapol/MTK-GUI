# -*- coding: utf-8 -*-
"""M165 commit 1: the node-02 parse also feeds the Channel Allocation
tables, and the exported rail string the runtime parsers key off.

M164 wired node 02 -> node 04 only.  ``imported["testable_nets"]`` was
never written, so ``ChannelAllocationPage`` stayed empty and
``auto_allocate`` had zero rows.  These tests pin the bridge and the
``U2355A AI`` export string.

Fixture workbooks are built here with openpyxl - the customer workbook
is not in the repo and must not enter it.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

openpyxl = pytest.importorskip("openpyxl")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.channel_allocation import (  # noqa: E402
    ChannelAllocationPage,
)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

RESULTS_SHEET = "RESULTS"
_HEADING_ROW = 8
_FIRST_DATA_ROW = 9


class _NullBar:
    """A progress bar that does nothing (no modal loop in tests)."""

    def __enter__(self):
        return lambda _value, _label: None

    def __exit__(self, *exc):
        return False


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def quiet_progress(monkeypatch):
    from mtkgui.gui import progress_dialog
    monkeypatch.setattr(progress_dialog, "busy_progress",
                        lambda *a, **k: _NullBar())


def _workbook(path):
    """Tiny Route B workbook: 2 power nets + 1 probeable clock."""
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = RESULTS_SHEET
    sheet.cell(row=_HEADING_ROW, column=2, value="STATIC IMPEDANCE TEST")
    sheet.cell(row=_HEADING_ROW, column=4, value="Reference Designator")
    sheet.cell(row=_HEADING_ROW, column=5, value="Expected Value")
    for offset, (net, test_point) in enumerate(
            (("VDD_3V3", "TP1.1"), ("VDD_1V8", "TP2.1"))):
        row = _FIRST_DATA_ROW + offset
        sheet.cell(row=row, column=3, value=net)
        sheet.cell(row=row, column=4, value=test_point)
        sheet.cell(row=row, column=5, value="> 10")

    voltage_row = _FIRST_DATA_ROW + 3
    sheet.cell(row=voltage_row, column=2, value="VOLTAGE MEASUREMENTS")
    sheet.cell(row=voltage_row, column=4, value="Reference Designator")
    sheet.cell(row=voltage_row, column=5, value="Min(V)")
    sheet.cell(row=voltage_row, column=6, value="Nominal(V)")
    sheet.cell(row=voltage_row, column=7, value="Max(V)")
    for offset, (net, test_point, nominal) in enumerate(
            (("VDD_3V3", "TP1.1", 3.3), ("VDD_1V8", "TP2.1", 1.8))):
        row = voltage_row + 1 + offset
        sheet.cell(row=row, column=3, value=net)
        sheet.cell(row=row, column=4, value=test_point)
        sheet.cell(row=row, column=5, value=nominal * 0.9)
        sheet.cell(row=row, column=6, value=nominal)
        sheet.cell(row=row, column=7, value=nominal * 1.1)

    freq_row = voltage_row + 4
    sheet.cell(row=freq_row, column=2, value="FREQUENCY MEASUREMENTS")
    sheet.cell(row=freq_row, column=4, value="Measure at")
    sheet.cell(row=freq_row, column=5, value="Min")
    sheet.cell(row=freq_row, column=6, value="Nominal")
    sheet.cell(row=freq_row, column=7, value="Max")
    # inside the 6 MHz counter range - a faster clock is an Other net
    sheet.cell(row=freq_row + 1, column=3, value="CLK_4M")
    sheet.cell(row=freq_row + 1, column=4, value="TP3.1")
    sheet.cell(row=freq_row + 1, column=6, value="4MHz")
    workbook.save(str(path))
    workbook.close()
    return path


def _seed_route_b(wizard, path) -> None:
    """Node 01 as the operator leaves it after importing the workbook."""
    wizard.goto("design_input")
    design = wizard._panels["design_input"]
    design.set_values({"ict_route": "excel",
                       "product_id": "96317",
                       "part_number": "FRDM-IMXRT700",
                       "ict_excel_file": str(path)})


def _bridged_allocation(wizard, tmp_path) -> ChannelAllocationPage:
    """Parse Route B in the wizard, then open the allocation page on the
    SAME model - the production path node 04's parse now feeds."""
    xlsx = _workbook(tmp_path / "ict.xlsx")
    _seed_route_b(wizard, xlsx)
    parse = wizard._panels["parse_ict"]
    wizard._parse_route_b(parse, notify=False)
    page = ChannelAllocationPage()
    page.set_model(wizard.model)
    return page


# ------------------------------------------------------- parse -> allocation
def test_route_b_parse_fills_testable_nets_for_the_allocation_tables(
        qapp, tmp_path):
    wizard = YamlBuildWizard()
    page = None
    try:
        page = _bridged_allocation(wizard, tmp_path)
        testable = wizard.model.imported["testable_nets"]
        assert set(testable) == {"VDD_3V3", "VDD_1V8", "CLK_4M"}
        assert testable["VDD_3V3"]["category"] == "Power"
        assert testable["VDD_3V3"]["members"] == ["TP1.1"]
        assert testable["CLK_4M"]["category"] == "Clock"
        assert [r.net for r in page.table_power.rows()] == \
            ["VDD_3V3", "VDD_1V8"]
        assert [r.net for r in page.table_clock.rows()] == ["CLK_4M"]
        # M102: a failed parse never touches the applied nets
        sentinel = {"KEEP": {"category": "Power", "members": ["U1.1"]}}
        wizard.model.imported["testable_nets"] = dict(sentinel)
        wizard.goto("design_input")
        wizard._panels["design_input"].set_values(
            {"ict_route": "excel",
             "ict_excel_file": str(tmp_path / "missing.xlsx")})
        wizard._parse_route_b(wizard._panels["parse_ict"], notify=False)
        assert wizard.model.imported["testable_nets"] == sentinel
    finally:
        if page is not None:
            page.deleteLater()
        wizard.deleteLater()


def test_allocation_power_rows_carry_u2355a_ai_string_after_auto_allocate(
        qapp, tmp_path):
    wizard = YamlBuildWizard()
    page = None
    try:
        page = _bridged_allocation(wizard, tmp_path)
        page.auto_allocate()
        channels = [r.power_rails for r in page.table_power.rows()]
        assert channels == ["U2355A AI01", "U2355A AI02"]
        for channel in channels:
            assert channel.startswith("U2355A AI")
            assert channel[len("U2355A AI"):].isdigit()
    finally:
        if page is not None:
            page.deleteLater()
        wizard.deleteLater()


def test_runtime_rail_parser_sees_the_exported_allocation(qapp, tmp_path):
    wizard = YamlBuildWizard()
    page = None
    try:
        page = _bridged_allocation(wizard, tmp_path)
        page.auto_allocate()
        exported = page.collect()
        assert [row["power_rails"] for row in exported["power"]] == \
            ["U2355A AI01", "U2355A AI02"]
        from mtkgui.main_window import MainWindow
        rails = MainWindow._rails_from_allocation(exported)
        assert [rail["name"] for rail in rails] == ["VDD_3V3", "VDD_1V8"]
        from mtkgui.gui.yamlbuild.ict_sequence import daq_ai_rail_count
        assert daq_ai_rail_count(exported) == 2
    finally:
        if page is not None:
            page.deleteLater()
        wizard.deleteLater()
