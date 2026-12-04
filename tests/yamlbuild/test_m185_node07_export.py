# -*- coding: utf-8 -*-
"""M185 C: node 07 exports the MTK ICT Excel Sheet from its own button.

The panel gains a read-only sheet path, a Browse control and one explicit
``YAML → MTK Excel`` button.  The button is gated on validation + an ICT
block, writes the fresh four-sheet workbook, and reports the Route C
round trip.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("openpyxl")

import openpyxl  # noqa: E402

from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QFileDialog,
    QLineEdit,
    QPushButton,
)

from mtkgui.gui.yamlbuild.apply_save_panel import ApplySavePanel  # noqa: E402
from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402

_REQUIRED = {
    "design_input": {
        "product_id": "FRDM-IMX700", "part_number": "96317",
        "sw_version": "1.0.0", "hw_version": "A",
        "batch": "MP (Production)",
    },
    "instruments": {
        "psu_visa": "TCPIP0::192.168.1.20::inst0",
        "daq_visa": "GPIB0::9::INSTR", "dmm_visa": "",
        "self_test": "true",
    },
    "parse_ict": {"netlist_file": "design.net"},
    "fct_build": {"flow_steps": "step1\nstep2",
                  "yield_threshold_pct": "98.0",
                  "exception_branch": "stop", "case_link": ""},
}

POWER = [
    {"net": "VDD_1V8", "test_point": "TP1.1", "r_gnd_min_ohm": "8",
     "nominal_v": "1.800", "lower_v": "1.710", "upper_v": "1.890"},
    {"net": "VDD_3V3", "test_point": "TP2.1", "r_gnd_min_ohm": "12",
     "nominal_v": "3.300", "lower_v": "3.135", "upper_v": "3.465"},
]
CLOCK = [{
    "net": "XTAL_32K", "test_point": "TP3.1", "nominal_khz": "32.768",
    "tolerance_ppm": "30.5", "lower_khz": "32.767", "upper_khz": "32.769",
}]

DEFAULT_SHEET = "MTK_ICT_FRDM-IMX700_96317_revA.xlsx"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """Route the default sheet path into tmp_path."""
    import mtkgui.app_paths as app_paths
    monkeypatch.setattr(app_paths, "work_dir", lambda: tmp_path)


def _valid_model() -> YamlBuildModel:
    model = YamlBuildModel()
    for key, params in _REQUIRED.items():
        model.set_params(key, {**model.get_params(key), **params})
    model.set_channel_allocation({"power": [dict(r) for r in POWER],
                                  "clock": [dict(r) for r in CLOCK]})
    model.set_parsed_nets({"gnd_nets": ["GND", "AGND"]})
    return model


def _panel(model) -> ApplySavePanel:
    panel = ApplySavePanel()
    panel.set_values(model)
    return panel


def _widget(panel, name):
    for widget in panel.findChildren(QLineEdit) + \
            panel.findChildren(QPushButton):
        if widget.objectName() == name:
            return widget
    raise AssertionError(f"{name} not found")


def test_export_button_and_default_name(qapp, tmp_path):
    """The three widgets exist and the field shows the default name."""
    panel = _panel(_valid_model())
    try:
        path_field = _widget(panel, "node07SheetPath")
        _widget(panel, "node07SheetBrowse")
        export_btn = _widget(panel, "node07SheetExport")
        assert path_field.isReadOnly()
        assert export_btn.text() == "YAML → MTK Excel"

        panel.set_target(tmp_path / "plan")
        panel.refresh()
        assert path_field.text() == str(tmp_path / DEFAULT_SHEET)
    finally:
        panel.deleteLater()


def test_export_is_disabled_while_validation_fails(qapp):
    """A model with validation errors disables the export button."""
    panel = _panel(YamlBuildModel())          # every module empty/invalid
    try:
        export_btn = _widget(panel, "node07SheetExport")
        assert not export_btn.isEnabled()
        assert export_btn.toolTip() == \
            "Fix the validation findings before exporting"
    finally:
        panel.deleteLater()


def test_export_writes_four_sheets_without_a_dialog(qapp, tmp_path,
                                                    monkeypatch):
    """export_sheet_to writes the workbook directly - no file dialog."""
    panel = _panel(_valid_model())
    try:
        def boom(*a, **k):
            raise AssertionError("no dialog must open")

        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            staticmethod(boom))
        path = tmp_path / "sheet.xlsx"
        rows = panel.export_sheet_to(path)
        assert rows > 0
        book = openpyxl.load_workbook(path)
        assert book.sheetnames == ["Info", "R-GND", "Voltage", "Clock"]
        assert panel.lbl_saved.text().startswith("Exported:")
    finally:
        panel.deleteLater()


def test_no_ict_block_disables_the_export(qapp):
    """A plan with ``ict_block_enabled = false`` disables the export."""
    model = _valid_model()
    design = dict(model.get_params("design_input"))
    design["ict_block_enabled"] = "false"
    model.set_params("design_input", design)
    panel = _panel(model)
    try:
        export_btn = _widget(panel, "node07SheetExport")
        assert not export_btn.isEnabled()
        assert export_btn.toolTip() == "no ICT block in this plan"
    finally:
        panel.deleteLater()
