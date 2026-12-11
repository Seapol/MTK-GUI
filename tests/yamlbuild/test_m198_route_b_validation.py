# -*- coding: utf-8 -*-
"""Route B import validation (2026-12-09).

The traditional ICT workbook must carry the three blocks and the
nominal/test-point columns node 02 consumes.  A rejected workbook writes
nothing; a valid one mirrors every check to the Event Log.
"""
from __future__ import annotations

import os

import pytest

openpyxl = pytest.importorskip("openpyxl")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from mtkgui.gui.yamlbuild.design_input_panel import DesignInputPanel  # noqa: E402
from mtkgui.ict.netparse.route_b import parse_results_sheet  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(__file__), "..", "fixtures")
VARIANT = os.path.join(
    FIXTURES,
    "96317_FRDM-IMXRT700_SPREADSHEET_revA_for_production_variant_TP11.xlsx")
QFILE_PATCH = "PySide6.QtWidgets.QFileDialog.getOpenFileName"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _write(path, include_voltage=True, include_frequency=True,
           nominal_header=True, freq_nominal_header=True):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "RESULTS"
    ws.append([2, "STATIC IMPEDANCE TEST", "x",
               "Reference Designator", "Expected Value"])
    ws.append([None, None, "SYS_5V0", "TP35.1", "> 10"])
    if include_voltage:
        ws.append([3, "VOLTAGE MEASUREMENTS", "x",
                   "Reference Designator", "Min(V)",
                   "Nominal(V)" if nominal_header else "Other",
                   "Max(V)"])
        ws.append([None, None, "SYS_5V0", "TP35.1", "4.5", "5", "5.25"])
    if include_frequency:
        ws.append([4, "FREQUENCY MEASUREMENTS", "x",
                   "Measure at", "Min",
                   "Nominal" if freq_nominal_header else "Other", "Max"])
        ws.append([None, None, "CLK_24M", "TP1.1",
                   "23999760", "24000000", "24000240"])
    wb.save(str(path))
    return path


def test_real_workbook_passes_all_route_b_checks():
    result = parse_results_sheet(VARIANT)
    assert result.validation_ok is True
    names = {check.name for check in result.checks if check.ok}
    assert "VOLTAGE MEASUREMENTS block" in names
    assert "VOLTAGE MEASUREMENTS Nominal(V) column" in names
    assert "FREQUENCY MEASUREMENTS block" in names


def test_production_workbook_rtc_gets_a_point_and_is_accepted():
    """The RTC (32.768 kHz, no TP) gets a verification point."""
    path = os.path.join(
        FIXTURES,
        "96317_FRDM-IMXRT700_SPREADSHEET_revA_for_production.xlsx")
    result = parse_results_sheet(path)
    assert result.validation_ok is True
    assert "SE Clock 3" in result.summary()
    rtc = [n for n in result.nets
           if n.category == "SE Clock" and n.nominal == "32.768"][0]
    assert rtc.nominal == "32.768"
    assert rtc.note.startswith("no TP in the sheet - test point added")
    assert "FREQUENCY MEASUREMENTS block" in {
        check.name for check in result.checks if check.ok}


def test_missing_voltage_block_is_rejected(tmp_path):
    result = parse_results_sheet(
        str(_write(tmp_path / "no-voltage.xlsx", include_voltage=False)))
    assert result.validation_ok is False
    assert "VOLTAGE MEASUREMENTS block" in result.validation_error


def test_missing_nominal_column_is_rejected(tmp_path):
    result = parse_results_sheet(
        str(_write(tmp_path / "no-nominal.xlsx", nominal_header=False)))
    assert result.validation_ok is False
    assert "VOLTAGE MEASUREMENTS Nominal(V) column" in \
        result.validation_error


def test_missing_frequency_nominal_column_is_rejected(tmp_path):
    result = parse_results_sheet(
        str(_write(tmp_path / "no-freq-nominal.xlsx",
                   freq_nominal_header=False)))
    assert result.validation_ok is False
    assert "FREQUENCY MEASUREMENTS Nominal column" in \
        result.validation_error


def test_missing_frequency_block_is_rejected(tmp_path):
    result = parse_results_sheet(
        str(_write(tmp_path / "no-frequency.xlsx",
                   include_frequency=False)))
    assert result.validation_ok is False
    assert "FREQUENCY MEASUREMENTS block" in result.validation_error


def test_valid_import_logs_every_check_and_selects_route_b(
        qapp, tmp_path, monkeypatch):
    logs: list[tuple[str, str]] = []
    panel = DesignInputPanel()
    panel.task_log.connect(lambda level, text: logs.append((level, text)))
    monkeypatch.setattr(QFILE_PATCH,
                        staticmethod(lambda *a, **k: (VARIANT, "")))
    try:
        panel._import_ict_excel()
        assert panel.radio_excel.isChecked()
        assert panel._current_route() == "excel"
        assert panel._ict_excel_path == VARIANT
        assert any("VOLTAGE MEASUREMENTS Nominal(V) column" in text
                   for level, text in logs if level == "INFO")
        assert any("Route B workbook accepted" in text
                   for _level, text in logs)
    finally:
        panel.deleteLater()


def test_rejected_import_writes_nothing_and_logs_the_reason(
        qapp, tmp_path, monkeypatch):
    logs: list[tuple[str, str]] = []
    invalid = _write(tmp_path / "bad.xlsx", include_voltage=False)
    panel = DesignInputPanel()
    panel.task_log.connect(lambda level, text: logs.append((level, text)))
    monkeypatch.setattr(QFILE_PATCH,
                        staticmethod(lambda *a, **k: (str(invalid), "")))
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    try:
        panel._import_ict_excel()
        assert panel._ict_excel_path == ""
        assert panel._current_route() == "files"
        assert any(level == "ERROR" and "VOLTAGE MEASUREMENTS block" in text
                   for level, text in logs)
    finally:
        panel.deleteLater()
