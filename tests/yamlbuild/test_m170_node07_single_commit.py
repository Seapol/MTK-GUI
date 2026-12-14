# -*- coding: utf-8 -*-
"""Node 07's single commit path: the Release button.

M170 removed the duplicate save buttons and made the padlock the only
commit; M203 replaced that padlock with the release action.  These tests
pin the browsed/default target, the atomic write, the reload comparison,
the overwrite question and the abort/failure behaviour.
"""
from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")

import yaml  # noqa: E402

from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QFileDialog,
    QLabel,
    QMessageBox,
    QPushButton,
)

from mtkgui.gui.yamlbuild.apply_save_panel import (  # noqa: E402
    ApplySavePanel,
    BROWSE_SIZE,
    STATE_RELEASED,
)
from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402
from mtkgui.gui.yamlbuild.publish import (  # noqa: E402
    release_required_keys,
    verify_plan_roundtrip,
)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

#: every required field of the modules that validate_all() checks
_REQUIRED = {
    "design_input": {
        "product_id": "P001", "part_number": "MTK12345",
        "sw_version": "1.2.3", "hw_version": "A",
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

_SAVE_LABELS = ("Apply & Save Yaml", "Save as new yaml",
                "Export MTK ICT Excel Sheet…")


class _NullBar:
    def __enter__(self):
        return lambda _value, _label: None

    def __exit__(self, *exc):
        return False


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """Every write (release / archive / target) stays inside tmp_path."""
    import mtkgui.app_paths as app_paths
    from mtkgui.gui import progress_dialog
    monkeypatch.setattr(app_paths, "work_dir", lambda: tmp_path)
    monkeypatch.setattr(progress_dialog, "busy_progress",
                        lambda *a, **k: _NullBar())
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warnings.append(
                            str(a[2]) if len(a) > 2 else "") or 0))
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    return warnings


def _model() -> YamlBuildModel:
    model = YamlBuildModel()
    model.enable_all()
    for key, params in _REQUIRED.items():
        model.set_params(key, {**model.get_params(key), **params})
    return model


def _locked_model() -> YamlBuildModel:
    model = _model()
    for key in release_required_keys(model):
        model.set_locked(key, True)
    return model


def _wizard(model: YamlBuildModel | None = None) -> YamlBuildWizard:
    return YamlBuildWizard(model=model or _locked_model())


# -------------------------------------------------------- the button removal
def test_node07_has_no_duplicate_save_buttons(qapp):
    wizard = _wizard()
    try:
        panel = wizard._panels["apply_save"]
        texts = [button.text() for button in
                 panel.findChildren(QPushButton)]
        for label in _SAVE_LABELS:
            assert label not in texts
        assert "Browse…" in texts
        # the export stays reachable from the main-window menu
        from mtkgui.main_window import MainWindow
        assert callable(getattr(MainWindow, "_export_mtk_sheet_menu", None))
        assert callable(getattr(panel, "export_sheet_dialog", None))
    finally:
        wizard.deleteLater()


# -------------------------------------------------------------- the target
def test_target_file_is_read_only_and_browsable(qapp, tmp_path, monkeypatch):
    wizard = _wizard()
    try:
        panel = wizard._panels["apply_save"]
        assert panel.edit_target.isReadOnly()
        browse = next(button for button in panel.findChildren(QPushButton)
                      if button.text() == "Browse…")
        assert browse.minimumWidth() >= BROWSE_SIZE[0]
        assert browse.minimumHeight() >= BROWSE_SIZE[1]
        chosen = tmp_path / "x"
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            staticmethod(lambda *a, **k: (str(chosen), "")))
        assert panel.browse_target() is True
        assert panel.edit_target.text() == str(chosen.with_suffix(".yaml"))
        assert panel.target_path() == chosen.with_suffix(".yaml")
        assert panel.lbl_saved.text() == \
            f"Releases to {chosen.with_suffix('.yaml')}"
    finally:
        wizard.deleteLater()


def test_browse_rejects_a_name_without_extension(qapp, tmp_path, monkeypatch):
    wizard = _wizard()
    try:
        panel = wizard._panels["apply_save"]
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            staticmethod(lambda *a, **k: (str(tmp_path / "report"), "")))
        assert panel.browse_target() is True
        assert panel.target_path().name == "report.yaml"
        assert panel.edit_target.text().endswith("report.yaml")
    finally:
        wizard.deleteLater()


# ------------------------------------------------------- the release commit
def test_release_writes_then_reloads_the_chosen_target(qapp, tmp_path):
    wizard = _wizard()
    try:
        panel = wizard._panels["apply_save"]
        target = tmp_path / "picked" / "plan"
        panel.set_target(target)
        status = QLabel()
        released: list[str] = []
        wizard.test_workflow_requested.connect(released.append)
        wizard._toggle_lock("apply_save", panel, lambda: None, status)
        path = tmp_path / "picked" / "plan.yaml"
        assert path.is_file()
        # 07 is never part of the lock set
        assert not wizard.model.is_locked("apply_save")
        assert wizard.model.is_released()
        assert panel.release_state() == STATE_RELEASED
        assert status.text() == "RELEASED · plan.yaml"
        text = path.read_text(encoding="utf-8")
        assert "Draft" not in text
        document = yaml.safe_load(text)
        assert document["plan"]["kind"] == "release"
        assert document["plan"]["locked"] is True
        assert "apply_save" not in (document["yaml_build"].get("locks") or {})
        effective = wizard.model.to_effective_dict()["yaml_build"]
        assert document["yaml_build"]["plan_version"] == \
            effective["plan_version"]
        assert set(document["yaml_build"]["modules"]) == \
            set(effective["modules"])
        ok, reason = verify_plan_roundtrip(path, document)
        assert ok, reason
        # the Go to Test Workflow button only appears after a release
        assert released == []
        panel._emit_test_workflow()
        assert released == [str(path)]
    finally:
        wizard.deleteLater()


def test_release_without_a_target_uses_the_project_release_name(
        qapp, tmp_path, monkeypatch):
    wizard = _wizard()
    try:
        panel = wizard._panels["apply_save"]
        # no Browse dialog may appear: the default is deterministic
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            staticmethod(lambda *a, **k: pytest.fail("Browse was opened")))
        status = QLabel()
        wizard._toggle_lock("apply_save", panel, lambda: None, status)
        path = panel.target_path()
        assert path is not None and path.is_file()
        assert path.name.endswith("_HW-A_SW-1.2.3_rev-1.0.0.yaml")
        assert "Draft" not in path.name
        assert wizard.model.is_released()
    finally:
        wizard.deleteLater()


def test_release_is_refused_while_an_upstream_node_is_unlocked(
        qapp, tmp_path, isolated):
    model = _locked_model()
    model.set_locked("parse_ict", False)
    wizard = _wizard(model)
    try:
        panel = wizard._panels["apply_save"]
        panel.set_target(tmp_path / "plan")
        status = QLabel()
        wizard._toggle_lock("apply_save", panel, lambda: None, status)
        assert status.text() == "Not released - fix the findings"
        assert not wizard.model.is_released()
        assert any("02 · Parse nets for ICT is not locked" in text
                   for text in isolated)
        assert list(tmp_path.rglob("*.yaml")) == []
    finally:
        wizard.deleteLater()


def test_same_name_asks_before_overwriting(qapp, tmp_path, monkeypatch,
                                           isolated):
    asked: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *a, **k: (asked.append(str(a[2]) if len(a) > 2
                                                     else ""),
                                      QMessageBox.StandardButton.Yes)[1]))
    wizard = _wizard()
    try:
        panel = wizard._panels["apply_save"]
        target = tmp_path / "same.yaml"
        target.write_text("old: true\n", encoding="utf-8")
        panel.set_target(target)
        status = QLabel()
        wizard._toggle_lock("apply_save", panel, lambda: None, status)
        assert asked and "already exists" in asked[0]
        assert yaml.safe_load(target.read_text(encoding="utf-8"))["plan"][
            "kind"] == "release"
    finally:
        wizard.deleteLater()


def test_declining_the_overwrite_keeps_the_old_file(qapp, tmp_path,
                                                   monkeypatch):
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    wizard = _wizard()
    try:
        panel = wizard._panels["apply_save"]
        target = tmp_path / "same.yaml"
        target.write_text("old: true\n", encoding="utf-8")
        panel.set_target(target)
        status = QLabel()
        wizard._toggle_lock("apply_save", panel, lambda: None, status)
        assert status.text() == "Not released - fix the findings"
        assert target.read_text(encoding="utf-8") == "old: true\n"
        assert not wizard.model.is_released()
    finally:
        wizard.deleteLater()


@pytest.mark.skipif(
    os.name != "posix",
    reason="chmod 0o500 does not make a directory read-only on Windows, "
           "so the write cannot fail there (M245)")
def test_release_never_leaves_a_partial_file(qapp, tmp_path, isolated):
    read_only = tmp_path / "ro"
    read_only.mkdir()
    os.chmod(read_only, 0o500)
    try:
        wizard = _wizard()
        try:
            panel = wizard._panels["apply_save"]
            panel.set_target(read_only / "plan")
            status = QLabel()
            wizard._toggle_lock("apply_save", panel, lambda: None, status)
            assert not wizard.model.is_released()
            assert list(read_only.iterdir()) == []
            assert any("plan.yaml" in text for text in isolated)
        finally:
            wizard.deleteLater()
    finally:
        os.chmod(read_only, 0o700)
