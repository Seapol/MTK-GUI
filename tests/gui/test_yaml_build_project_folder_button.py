# -*- coding: utf-8 -*-
"""M191 commit 2 - the Design Input 01 project-folder control."""
from __future__ import annotations

from contextlib import contextmanager

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from mtkgui.gui.yamlbuild.design_input_panel import DesignInputPanel  # noqa: E402
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

FOLDER = "96317_FRDM-IMXRT700_RevA"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@contextmanager
def _null_progress(*_args, **_kwargs):
    yield lambda *_a, **_k: None


def _fill(panel: DesignInputPanel) -> None:
    panel.edit_product_id.setText("96317")
    panel.edit_part_number.setText("FRDM-IMXRT700")
    panel.combo_sw_revision.setCurrentText("Rev A")
    panel.combo_hw_revision.setCurrentText("Rev B")
    panel.combo_batch.setCurrentText("MP (Production)")


def _no_dialogs(monkeypatch):
    shown: list = []
    monkeypatch.setattr(
        QMessageBox, "information",
        staticmethod(lambda *a, **k: shown.append(("info", a))))
    monkeypatch.setattr(
        QMessageBox, "warning",
        staticmethod(lambda *a, **k: shown.append(("warn", a))))
    return shown


def test_button_disabled_until_five_fields_present(qapp):
    panel = DesignInputPanel()
    try:
        panel.combo_batch.setCurrentIndex(-1)
        assert not panel.btn_project_folder.isEnabled()
        panel.edit_product_id.setText("96317")
        panel.edit_part_number.setText("FRDM-IMXRT700")
        panel.combo_sw_revision.setCurrentText("Rev A")
        panel.combo_hw_revision.setCurrentText("Rev B")
        assert not panel.btn_project_folder.isEnabled()
        panel.combo_batch.setCurrentText("MP (Production)")
        assert panel.btn_project_folder.isEnabled()
    finally:
        panel.deleteLater()


def test_button_creates_folder_and_json(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("MTKGUI_PROJECTS_DIR", str(tmp_path / "projects"))
    panel = DesignInputPanel()
    try:
        _fill(panel)
        result = panel.generate_project_folder(notify=False)
        assert result["status"] == "created"
        folder = tmp_path / "projects" / FOLDER
        assert (folder / "project.json").is_file()
        assert panel.lbl_project_folder.text()
    finally:
        panel.deleteLater()


def test_button_on_existing_folder_sets_exists(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("MTKGUI_PROJECTS_DIR", str(tmp_path / "projects"))
    panel = DesignInputPanel()
    try:
        _fill(panel)
        panel.generate_project_folder(notify=False)
        folder = tmp_path / "projects" / FOLDER
        marker = folder / "assets" / "keep.txt"
        marker.write_text("keep", encoding="utf-8")

        result = panel.generate_project_folder(notify=False)

        assert result["status"] == "exists"
        assert marker.read_text(encoding="utf-8") == "keep"
    finally:
        panel.deleteLater()


def _prepared_wizard(monkeypatch, tmp_path):
    from mtkgui.gui import progress_dialog

    monkeypatch.setenv("MTKGUI_PROJECTS_DIR", str(tmp_path / "projects"))
    monkeypatch.setattr(progress_dialog, "busy_progress", _null_progress)
    monkeypatch.setattr(
        "mtkgui.gui.yamlbuild.publish.verify_plan_roundtrip",
        lambda *a, **k: (True, ""))
    wizard = YamlBuildWizard()
    monkeypatch.setattr(wizard, "refresh_spf_payload", lambda: None)
    monkeypatch.setattr(wizard, "_auto_parse_after_lock", lambda: None)
    panel = wizard._panels["design_input"]
    _fill(panel)
    panel.chk_ict.setChecked(False)
    panel.chk_fct.setChecked(True)
    return wizard, panel


def test_lock_next_creates_folder_without_dialog(qapp, tmp_path, monkeypatch):
    shown = _no_dialogs(monkeypatch)
    wizard, panel = _prepared_wizard(monkeypatch, tmp_path)
    try:
        ok, message = wizard._check_and_lock("design_input", panel)

        assert ok is True, message
        assert (tmp_path / "projects" / FOLDER / "project.json").is_file()
        assert shown == []
    finally:
        wizard.deleteLater()


def test_lock_next_failure_only_warns(qapp, tmp_path, monkeypatch):
    wizard, panel = _prepared_wizard(monkeypatch, tmp_path)
    logs: list = []
    wizard.task_log.connect(lambda level, msg: logs.append((level, msg)))

    def boom(notify=True):
        raise RuntimeError("boom")

    panel.generate_project_folder = boom
    monkeypatch.setattr(
        "mtkgui.gui.yamlbuild.steps_v2.save_draft",
        lambda model: tmp_path / "draft.yaml")
    try:
        ok, message = wizard._check_and_lock("design_input", panel)

        assert ok is True, message
        assert wizard.model.is_locked("design_input") is True
        assert ("WARNING", "Project folder not generated: boom") in logs
    finally:
        wizard.deleteLater()
