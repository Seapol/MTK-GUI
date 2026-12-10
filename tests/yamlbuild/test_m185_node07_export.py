# -*- coding: utf-8 -*-
"""M185 C / M203 D: node 07 exports the MTK ICT Sheet - after the release.

The panel gains a read-only sheet path, a Browse control and one explicit
``YAML → MTK Excel`` button.  M203 makes the export a POST-RELEASE action:
only a released plan (every required node locked + the release written)
may be exported, and the default name carries the release revision.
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
    QMessageBox,
    QPushButton,
)

from mtkgui.gui.yamlbuild.apply_save_panel import ApplySavePanel  # noqa: E402
from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402
from mtkgui.gui.yamlbuild.publish import release_required_keys  # noqa: E402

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

DEFAULT_SHEET = "MTK_ICT_FRDM-IMX700_96317_revA_rev-1.0.0.xlsx"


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


def _released_model() -> YamlBuildModel:
    model = _valid_model()
    model.enable_all()
    for key in release_required_keys(model):
        model.set_locked(key, True)
    model.mark_released()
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
    """The three widgets exist and the field shows the release revision."""
    panel = _panel(_released_model())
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


def test_export_is_disabled_until_the_plan_is_released(qapp):
    """An unreleased plan disables the export with the release message."""
    panel = _panel(YamlBuildModel())          # every module empty
    try:
        export_btn = _widget(panel, "node07SheetExport")
        assert not export_btn.isEnabled()
        assert export_btn.toolTip() == \
            "Release the plan in 07 before exporting the sheet"
    finally:
        panel.deleteLater()


def test_export_writes_four_sheets_without_a_dialog(qapp, tmp_path,
                                                    monkeypatch):
    """export_sheet_to writes the workbook directly - no file dialog."""
    panel = _panel(_released_model())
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
    for key in release_required_keys(model):
        model.set_locked(key, True)
    model.mark_released()
    panel = _panel(model)
    try:
        export_btn = _widget(panel, "node07SheetExport")
        assert not export_btn.isEnabled()
        assert export_btn.toolTip() == "no ICT block in this plan"
    finally:
        panel.deleteLater()


def test_target_change_moves_the_default_sheet_path(qapp, tmp_path):
    """Choosing a YAML target moves the default sheet into its folder."""
    panel = _panel(_released_model())
    try:
        panel.set_target(tmp_path / "picked" / "plan")
        assert panel.sheet_path() == tmp_path / "picked" / DEFAULT_SHEET
        assert _widget(panel, "node07SheetPath").text() == \
            str(tmp_path / "picked" / DEFAULT_SHEET)
        # A second target change follows the same rule without refresh().
        panel.set_target(tmp_path / "other" / "plan")
        assert panel.sheet_path() == tmp_path / "other" / DEFAULT_SHEET
    finally:
        panel.deleteLater()


def test_browsed_sheet_path_survives_refresh(qapp, tmp_path, monkeypatch):
    """An explicit sheet path is not overwritten by the default repaint."""
    panel = _panel(_released_model())
    try:
        picked = tmp_path / "chosen" / "book"
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            staticmethod(lambda *a, **k: (str(picked), "")))
        assert panel.browse_sheet() is True
        assert panel.sheet_path() == picked.with_suffix(".xlsx")
        panel.refresh()
        assert panel.sheet_path() == picked.with_suffix(".xlsx")
        assert _widget(panel, "node07SheetPath").text() == \
            str(picked.with_suffix(".xlsx"))
    finally:
        panel.deleteLater()


def test_an_upstream_unlock_disables_the_export(qapp):
    """Releasing then unlocking a node turns the export off again."""
    model = _released_model()
    panel = _panel(model)
    try:
        export_btn = _widget(panel, "node07SheetExport")
        assert export_btn.isEnabled()
        model.set_locked("parse_ict", False)
        panel.refresh()
        assert not export_btn.isEnabled()
        assert export_btn.toolTip() == \
            "Release the plan in 07 before exporting the sheet"
    finally:
        panel.deleteLater()


def test_direct_export_refuses_an_unreleased_model(qapp, tmp_path,
                                                   monkeypatch):
    """export_sheet_to is safe when called outside the gated button."""
    warnings: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "warning",
        staticmethod(lambda *a, **k: warnings.append(
            str(a[2]) if len(a) > 2 else "") or 0))
    panel = _panel(_valid_model())            # valid, but not released
    try:
        path = tmp_path / "must_not_exist.xlsx"
        assert panel.export_sheet_to(path) == 0
        assert not path.exists()
        assert warnings and "Release the plan" in warnings[0]
    finally:
        panel.deleteLater()
