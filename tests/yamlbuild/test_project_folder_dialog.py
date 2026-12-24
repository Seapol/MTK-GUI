# -*- coding: utf-8 -*-
"""Node 01 Generate Project Folder modal and report path wiring."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox  # noqa: E402

from mtkgui import report_paths  # noqa: E402
from mtkgui.gui.yamlbuild import project_folder as pf  # noqa: E402
from mtkgui.gui.yamlbuild.design_input_panel import DesignInputPanel  # noqa: E402
from mtkgui.gui.yamlbuild.project_folder_dialog import (  # noqa: E402
    ProjectFolderDialog,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def reset_override():
    report_paths.set_project_report_folder(None)
    yield
    report_paths.set_project_report_folder(None)


VALUES = {
    "product_id": "96317",
    "part_number": "FRDM-IMX93",
    "sw_version": "EVT",
    "hw_version": "A1",
    "batch": "Proto-1",
    "dut_board_software": "linux",
}


def test_dialog_defaults_and_create_payload(qapp, tmp_path):
    root = tmp_path / "projects"
    report_default = tmp_path / "work" / "DUT_Reports" / "96317" / "runs"
    dlg = ProjectFolderDialog(values=VALUES, root=root,
                              report_default=report_default)
    try:
        name = pf.project_folder_name(
            VALUES["product_id"], VALUES["part_number"], VALUES["sw_version"])
        project = root / name
        assert Path(dlg.project_edit.text()) == project
        assert Path(dlg.assets_edit.text()) == project / "assets"
        assert Path(dlg.report_edit.text()) == report_default
        assert dlg.chk_copy_assets.isChecked() is True  # Linux default
        assert not project.exists()  # nothing written until Create is clicked

        dlg.btn_create.click()
        assert dlg.result() == QDialog.DialogCode.Accepted
        payload = dlg.result_payload
        assert payload["status"] == pf.STATUS_CREATED
        assert Path(payload["path"]) == project
        assert Path(payload["assets_folder"]) == project / "assets"
        assert Path(payload["dut_report_folder"]) == report_default
        assert payload["copy_builtin_assets"] is True
        assert (project / "assets").is_dir()
        assert (project / "exports").is_dir()
        assert not (project / "runs").exists()
        assert not report_default.exists()  # created on first run only
        meta = json.loads((project / "project.json").read_text(encoding="utf-8"))
        assert meta["assets_folder"] == str(project / "assets")
        assert meta["dut_report_folder"] == str(report_default)
        assert meta["copy_builtin_assets"] is True
    finally:
        dlg.deleteLater()


def test_empty_assets_allowed_when_template_copy_unchecked(qapp, tmp_path,
                                                            monkeypatch):
    root = tmp_path / "projects"
    report_default = tmp_path / "work" / "DUT_Reports" / "96317" / "runs"
    values = dict(VALUES, dut_board_software="bare_metal")
    dlg = ProjectFolderDialog(values=values, root=root,
                              report_default=report_default)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(
        lambda *a, **k: warnings.append(a[2] if len(a) > 2 else "")))
    try:
        assert dlg.chk_copy_assets.isChecked() is False  # bare metal default
        dlg.assets_edit.setText("")
        dlg.btn_create.click()
        assert dlg.result() == QDialog.DialogCode.Accepted
        assert not warnings
        project = Path(dlg.result_payload["path"])
        assert (project / "assets").is_dir()
        assert list((project / "assets").iterdir()) == []
        assert dlg.result_payload["copy_builtin_assets"] is False
        assert Path(dlg.result_payload["assets_folder"]) == (
            project / "assets")

        # copy checked + empty assets must block with a warning
        dlg2 = ProjectFolderDialog(values=values, root=root,
                                   report_default=report_default)
        try:
            dlg2.chk_copy_assets.setChecked(True)
            dlg2.assets_edit.setText("")
            dlg2.btn_create.click()
            assert dlg2.result() != QDialog.DialogCode.Accepted
            assert any("Assets folder is empty" in w for w in warnings)
        finally:
            dlg2.deleteLater()
    finally:
        dlg.deleteLater()


def test_dialog_restores_saved_folders_from_values(qapp, tmp_path):
    root = tmp_path / "projects"
    custom_assets = tmp_path / "shared_assets"
    custom_report = tmp_path / "reports" / "96317" / "runs"
    values = dict(VALUES, assets_folder=str(custom_assets),
                  copy_builtin_assets=False,
                  dut_report_folder=str(custom_report))
    dlg = ProjectFolderDialog(values=values, root=root)
    try:
        assert Path(dlg.assets_edit.text()) == custom_assets
        assert Path(dlg.report_edit.text()) == custom_report
        assert dlg.chk_copy_assets.isChecked() is False
        dlg.btn_create.click()
        assert dlg.result() == QDialog.DialogCode.Accepted
        assert custom_assets.is_dir()
        assert dlg.result_payload["dut_report_folder"] == str(custom_report)
    finally:
        dlg.deleteLater()


def test_report_paths_project_override_and_plan_parser(tmp_path):
    runs = tmp_path / "DUT_Reports" / "96317" / "runs"
    report_paths.set_project_report_folder(str(runs))
    assert Path(report_paths.runs_folder()) == runs
    assert Path(report_paths.project_report_folder()) == runs
    plan = tmp_path / "96317_FRDM-IMX93.yaml"
    plan.write_text(yaml.safe_dump({
        "yaml_build": {"modules": {"design_input": {
            "dut_report_folder": str(runs)}}}
    }), encoding="utf-8")
    assert report_paths.dut_report_folder_from_plan(plan) == str(runs)
    report_paths.set_project_report_folder(None)
    assert report_paths.dut_report_folder_from_plan(plan) == str(runs)
    # default location is below work/DUT_Reports/<Core ID>/runs
    default = str(report_paths.default_dut_report_folder("96317"))
    assert default.replace("\\", "/").endswith(
        "DUT_Reports/96317/runs")


def test_node01_button_opens_dialog_and_stores_payload(qapp, tmp_path,
                                                        monkeypatch):
    import mtkgui.gui.yamlbuild.project_folder_dialog as pfd

    panel = DesignInputPanel()
    try:
        panel.edit_product_id.setText("96317")
        panel.edit_part_number.setText("FRDM-IMX93")
        panel._set_revision(panel.combo_sw_revision, "EVT")
        panel._set_revision(panel.combo_hw_revision, "A1")
        panel.set_batch("Proto-1")
        panel._refresh_project_folder_button()
        # sanity: button is enabled once the five identity fields are set
        assert panel.btn_project_folder.isEnabled()

        payload = {
            "status": pf.STATUS_CREATED,
            "path": str(tmp_path / "projects" / "96317_FRDM-IMX93"),
            "name": "96317_FRDM-IMX93",
            "message": "Project folder ready",
            "assets_folder": str(tmp_path / "shared_assets"),
            "copy_builtin_assets": False,
            "dut_report_folder": str(
                tmp_path / "DUT_Reports" / "96317" / "runs"),
        }
        opened = {}

        class _FakeDialog(ProjectFolderDialog):
            def __init__(self, parent=None, *, values=None, root=None,
                         report_default=None):
                opened["values"] = dict(values or {})
                self.result_payload = payload

            def exec(self):
                return QDialog.DialogCode.Accepted

        monkeypatch.setattr(pfd, "ProjectFolderDialog", _FakeDialog)
        result = panel.open_project_folder_dialog()
        assert result == payload
        assert opened["values"]["product_id"] == "96317"
        values = panel.values()
        assert values["assets_folder"] == payload["assets_folder"]
        assert values["copy_builtin_assets"] == "false"
        assert values["dut_report_folder"] == payload["dut_report_folder"]
    finally:
        panel.deleteLater()
