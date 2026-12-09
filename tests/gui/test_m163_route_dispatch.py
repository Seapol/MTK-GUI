# -*- coding: utf-8 -*-
"""M163-D1: node 02 Parse nets dispatches by the route node 01 records.

The defect: the Parse button was hardwired to Route A, so an imported
ICT Excel spreadsheet (Route B) parsed nothing and the warning blamed a
"NET file" this route never has.  These tests pin the dispatcher, the
route-specific wording, the import-selection and the zero-net message.

Fixture workbooks are built here with openpyxl - the customer workbook
is not in the repo and must not enter it.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

openpyxl = pytest.importorskip("openpyxl")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QMessageBox,
)

from mtkgui.gui.yamlbuild.design_input_panel import DesignInputPanel  # noqa: E402
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

QFILE_PATCH = "PySide6.QtWidgets.QFileDialog.getOpenFileName"
RESULTS_SHEET = "RESULTS"

#: the Route B table layout the importer reads: column B = block
#: heading, C = net name, D = test point, E = expected value
_HEADING_ROW = 8
_FIRST_DATA_ROW = 9
_NET_ROWS = (("VDD_3V3", "TP1.1"), ("VDD_1V8", "TP2.1"),
             ("VDD_CORE", "TP3.1"))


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


def _workbook(path, rows=_NET_ROWS, heading="STATIC IMPEDANCE TEST"):
    """Tiny Route B workbook: one block heading + the given net rows.

    The default fixture also carries the voltage and frequency blocks so
    node 01's Route B validation accepts it; ``heading=""`` keeps the
    legacy zero-net shape for the rejection test.
    """
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = RESULTS_SHEET
    if heading:
        sheet.cell(row=_HEADING_ROW, column=2, value=heading)
        sheet.cell(row=_HEADING_ROW, column=4,
                   value="Reference Designator")
        sheet.cell(row=_HEADING_ROW, column=5,
                   value="Expected Value")
    for offset, (net, tp) in enumerate(rows):
        row = _FIRST_DATA_ROW + offset
        sheet.cell(row=row, column=3, value=net)
        sheet.cell(row=row, column=4, value=tp)
        sheet.cell(row=row, column=5, value="> 10")
    if heading:
        voltage_row = _FIRST_DATA_ROW + len(rows) + 1
        sheet.cell(row=voltage_row, column=2,
                   value="VOLTAGE MEASUREMENTS")
        sheet.cell(row=voltage_row, column=4,
                   value="Reference Designator")
        sheet.cell(row=voltage_row, column=5, value="Min(V)")
        sheet.cell(row=voltage_row, column=6, value="Nominal(V)")
        sheet.cell(row=voltage_row, column=7, value="Max(V)")
        nominals = {"VDD_3V3": 3.3, "VDD_1V8": 1.8,
                    "VDD_CORE": 1.0}
        for offset, (net, _tp) in enumerate(rows):
            row = voltage_row + 1 + offset
            nominal = nominals.get(net, 3.3)
            sheet.cell(row=row, column=3, value=net)
            sheet.cell(row=row, column=4, value=f"TP{offset + 1}.1")
            sheet.cell(row=row, column=5, value=nominal * 0.9)
            sheet.cell(row=row, column=6, value=nominal)
            sheet.cell(row=row, column=7, value=nominal * 1.1)
        freq_row = voltage_row + len(rows) + 2
        sheet.cell(row=freq_row, column=2,
                   value="FREQUENCY MEASUREMENTS")
        sheet.cell(row=freq_row, column=4, value="Measure at")
        sheet.cell(row=freq_row, column=5, value="Min")
        sheet.cell(row=freq_row, column=6, value="Nominal")
        sheet.cell(row=freq_row, column=7, value="Max")
    workbook.save(str(path))
    workbook.close()
    return path


def _seed_route_b(wizard, path=None):
    """Node 01 as the operator leaves it after importing the workbook.

    The live node 01 panel wins over the model (M155 contract), so the
    seed goes through the panel - exactly like an import + selection.
    """
    wizard.goto("design_input")
    design = wizard._panels["design_input"]
    params = {
        "ict_route": "excel",
        "product_id": "96317",
        "part_number": "FRDM-IMXRT700",
    }
    if path is not None:
        params["ict_excel_file"] = str(path)
    design.set_values(params)


def _parse_panel(wizard):
    wizard.goto("parse_ict")
    return wizard._panels["parse_ict"]


# ------------------------------------------------------- Route B dispatch
def test_parse_button_on_route_b_loads_the_results_sheet(qapp, tmp_path):
    xlsx = _workbook(tmp_path / "ict.xlsx")
    wizard = YamlBuildWizard()
    try:
        _seed_route_b(wizard, xlsx)
        panel = _parse_panel(wizard)
        panel.btn_parse.click()
        state = panel.state()
        assert len(state.rows) == len(_NET_ROWS)
        assert state.route == "excel"
        assert panel.table.rowCount() == len(_NET_ROWS)
        assert "Power 3" in panel.lbl_summary.text()
    finally:
        wizard.deleteLater()


def test_parse_button_on_route_b_never_says_no_net_file(qapp, tmp_path,
                                                       monkeypatch):
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *a, **k: warnings.append(str(a[2])) or 0)
    xlsx = _workbook(tmp_path / "ict.xlsx")
    wizard = YamlBuildWizard()
    try:
        _seed_route_b(wizard, xlsx)
        panel = _parse_panel(wizard)
        panel.btn_parse.click()
        assert not warnings, warnings
        assert "NET file" not in panel.lbl_summary.text()
    finally:
        wizard.deleteLater()


def test_parse_button_on_route_b_empty_path_names_the_workbook(
        qapp, monkeypatch):
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *a, **k: warnings.append(str(a[2])) or 0)
    wizard = YamlBuildWizard()
    try:
        _seed_route_b(wizard)
        panel = _parse_panel(wizard)
        panel.btn_parse.click()
        assert warnings, "a missing workbook path must be reported"
        assert "No ICT Excel workbook is recorded" in warnings[0]
        assert "NET file" not in warnings[0]
        assert panel.lbl_summary.text().startswith("Parse failed")
    finally:
        wizard.deleteLater()


# --------------------------------------------------- import selects route
def test_import_ict_excel_selects_route_b(qapp, tmp_path, monkeypatch):
    xlsx = _workbook(tmp_path / "ict.xlsx")
    monkeypatch.setattr(QFILE_PATCH,
                        staticmethod(lambda *a, **k: (str(xlsx), "")))
    panel = DesignInputPanel()
    try:
        assert panel._current_route() == "files"   # the factory default
        panel._import_ict_excel()
        assert panel.radio_excel.isChecked()
        assert panel._current_route() == "excel"
        assert panel.values()["ict_route"] == "excel"
        # the selection must not clear the workbook just imported
        assert panel._ict_excel_path == str(xlsx)
    finally:
        panel.deleteLater()


def test_import_mtk_sheet_selects_route_c(qapp, tmp_path, monkeypatch):
    sheet = tmp_path / "mtk.xlsx"
    sheet.write_bytes(b"placeholder")

    class _FakeResult:
        gate_ok = True
        gate_error = ""

        def summary(self):
            return "Power 2 · Clock 0 · GND 0"

    monkeypatch.setattr(
        "mtkgui.ict.netparse.route_c.parse_mtk_sheet",
        lambda _path: _FakeResult())
    monkeypatch.setattr(QFILE_PATCH,
                        staticmethod(lambda *a, **k: (str(sheet), "")))
    panel = DesignInputPanel()
    try:
        panel._import_mtk_sheet()
        assert panel.radio_mtk.isChecked()
        assert panel._current_route() == "mtk_sheet"
        assert panel.values()["ict_route"] == "mtk_sheet"
        assert panel._mtk_sheet_path == str(sheet)
    finally:
        panel.deleteLater()


# ---------------------------------------------------------- zero nets
def test_route_b_zero_nets_is_rejected_by_layout(qapp, tmp_path,
                                                 monkeypatch):
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *a, **k: warnings.append(str(a[2])) or 0)
    # data rows with no block heading above them -> no required block
    xlsx = _workbook(tmp_path / "ict.xlsx", heading="")
    wizard = YamlBuildWizard()
    try:
        _seed_route_b(wizard, xlsx)
        panel = _parse_panel(wizard)
        panel.btn_parse.click()
        text = panel.lbl_summary.text()
        assert "Route B workbook rejected" in text
        assert "VOLTAGE MEASUREMENTS block" in text
        assert warnings and "VOLTAGE MEASUREMENTS block" in warnings[0]
    finally:
        wizard.deleteLater()
