# -*- coding: utf-8 -*-
"""M272: the Handle Draft menu button replacing the old resume strip."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from mtkgui import app_paths  # noqa: E402
from mtkgui.gui.yamlbuild import store  # noqa: E402
from mtkgui.gui.yamlbuild import wizard_shell as ws  # noqa: E402
from mtkgui.gui.yamlbuild.draft_actions import (  # noqa: E402
    HANDLE_DRAFT_WIDTH,
    DraftActionsButton,
    delete_draft_file,
    draft_state_for,
)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


# --------------------------------------------------------------- widget
def test_handle_draft_button_fixed_width_and_menu(qapp):
    button = DraftActionsButton()
    try:
        assert button.text() == "Handle Draft"
        assert button.objectName() == "HandleDraftButton"
        assert button.width() == HANDLE_DRAFT_WIDTH == 168
        assert button.menu is not None
        labels = [a.text() for a in button.menu.actions()]
        assert labels == [
            "Continue Draft", "Discard Draft", "Open Folder", "Dismiss"]
        names = [a.objectName() for a in button.menu.actions()]
        assert names == [
            "DraftContinueAction", "DraftDiscardAction",
            "DraftOpenFolderAction", "DraftDismissAction"]
        # no YAML loaded -> grey / disabled
        assert button.state() == "none"
        assert not button.isEnabled()
        assert button.highlighted() is False
    finally:
        button.deleteLater()


def test_handle_draft_button_states_and_signals(qapp, tmp_path, monkeypatch):
    from PySide6.QtGui import QDesktopServices
    opened = []
    monkeypatch.setattr(
        QDesktopServices, "openUrl",
        staticmethod(lambda url: opened.append(url.toLocalFile()) or True))
    draft = tmp_path / "P_Core_NA_rev_1.0.0_Draft.yaml"
    draft.write_text("yaml_build: {}\n", encoding="utf-8")

    button = DraftActionsButton()
    try:
        # Release YAML -> disabled
        button.set_state("release", str(draft))
        assert not button.isEnabled()
        assert button.highlighted() is False

        # Draft YAML -> enabled + highlighted
        button.set_state("draft", str(draft))
        assert button.isEnabled()
        assert button.highlighted() is True
        assert all(a.isEnabled() for a in button.menu.actions())

        seen = []
        button.continue_requested.connect(lambda: seen.append("continue"))
        button.discard_requested.connect(lambda: seen.append("discard"))
        button.dismiss_requested.connect(lambda: seen.append("dismiss"))
        button.open_folder_requested.connect(
            lambda path: seen.append(("open", path)))
        button.act_continue.trigger()
        button.act_discard.trigger()
        button.act_dismiss.trigger()
        button.act_open.trigger()
        assert seen[0] == "continue"
        assert seen[1] == "discard"
        assert seen[2] == "dismiss"
        assert seen[3] == ("open", str(tmp_path))
        assert len(opened) == 1
        from pathlib import Path
        assert Path(opened[0]) == tmp_path

        # Dismissed -> still enabled, no highlight, Dismiss itself disabled
        button.set_state("draft", str(draft), dismissed=True)
        assert button.isEnabled()
        assert button.highlighted() is False
        assert button.act_dismiss.isEnabled() is False
        assert button.act_continue.isEnabled() is True
        assert button.act_discard.isEnabled() is True

        # Active run -> locked / disabled even though a draft is loaded
        button.set_state("draft", str(draft), locked=True)
        assert not button.isEnabled()
        assert not button.act_discard.isEnabled()
    finally:
        button.deleteLater()


# ----------------------------------------------------------- state/delete
def test_draft_state_classification():
    class _Model:
        plan_kind = ""

    model = _Model()
    assert draft_state_for(model, "") == "none"
    assert draft_state_for(model, None) == "none"
    model.plan_kind = "release"
    assert draft_state_for(model, "/x/FRDM_rev-1.0.0.yaml") == "release"
    model.plan_kind = "draft"
    assert draft_state_for(model, "/x/any.yaml") == "draft"
    model.plan_kind = ""
    assert draft_state_for(
        model, "/x/FRDM_96411_EVT-(Proto-1)_rev_1.0.0_Draft.yaml") == "draft"
    assert draft_state_for(model, "C:/work/drafts/draft_20261221T181500.yaml") == "draft"
    assert draft_state_for(model, "/x/legacy_project.yaml") == "none"


def test_delete_draft_file_only_deletes_drafts(tmp_path):
    draft = tmp_path / "FRDM_96411_EVT-(Proto-1)_rev_1.0.0_Draft.yaml"
    draft.write_text("x", encoding="utf-8")
    ok, msg = delete_draft_file(draft)
    assert ok is True and msg == ""
    assert not draft.exists()
    # missing file already satisfies "the draft is gone"
    assert delete_draft_file(draft)[0] is True

    release = tmp_path / "FRDM_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml"
    release.write_text("x", encoding="utf-8")
    ok, msg = delete_draft_file(release)
    assert ok is False
    assert release.exists()
    ok, msg = delete_draft_file(draft, "release")
    assert ok is False


# --------------------------------------------------------------- wizard
def _wizard(qapp):
    wizard = YamlBuildWizard()
    wizard.model.set_params("design_input", {
        "product_id": "P001", "part_number": "MTK12345"})
    return wizard


def test_wizard_handle_draft_states(qapp, tmp_path):
    wizard = _wizard(qapp)
    try:
        button = wizard.draft_actions
        # no YAML -> disabled
        assert button.state() == "none"
        assert not button.isEnabled()

        # Release document -> disabled (even if a stale _Draft.yaml path exists)
        wizard.model.apply_yaml_dict({
            "plan": {"kind": "release", "plan_version": "1.0.0",
                     "core_id": "P001", "part_number": "MTK12345"},
            "yaml_build": {"locks": {}}}, validate_no_ui=False)
        wizard.set_project_path(str(tmp_path / "release.yaml"))
        assert wizard.draft_state() == "release"
        assert not button.isEnabled()
        assert button.highlighted() is False

        # Legacy draft without plan header -> recognised by _Draft.yaml
        wizard.model.apply_yaml_dict({"yaml_build": {"locks": {}}},
                                     validate_no_ui=False)
        draft = tmp_path / "P001_MTK12345_NA_rev_1.0.0_Draft.yaml"
        draft.write_text("yaml_build: {}\n", encoding="utf-8")
        wizard.set_project_path(str(draft))
        assert wizard.draft_state() == "draft"
        assert button.isEnabled()
        assert button.highlighted() is True

        # Close Yaml -> none / disabled again
        wizard.set_project_path(None)
        assert wizard.draft_state() == "none"
        assert not button.isEnabled()
    finally:
        wizard.deleteLater()


def test_wizard_continue_draft_dismiss_discard(qapp, tmp_path, monkeypatch):
    wizard = _wizard(qapp)
    try:
        for key in ("design_input", "parse_ict", "firmware"):
            wizard.model.set_locked(key, True)
        draft = tmp_path / "P001_MTK12345_NA_rev_1.0.0_Draft.yaml"
        draft.write_text("yaml_build: {}\n", encoding="utf-8")
        wizard.set_project_path(str(draft))
        button = wizard.draft_actions
        assert button.highlighted() is True

        # Dismiss hides only the highlight; file and state stay.
        button.act_dismiss.trigger()
        qapp.processEvents()
        assert wizard.draft_state() == "draft"
        assert button.isEnabled() is True
        assert button.highlighted() is False
        assert draft.exists()

        # Continue Draft: hide alert and land on first unlocked node.
        wizard.set_project_path(str(draft))  # same path stays dismissed
        assert button.highlighted() is False
        button.act_continue.trigger()
        qapp.processEvents()
        assert wizard.current == "equipment"
        assert draft.exists()
        assert button.highlighted() is False

        # Discard Draft: No keeps everything; Yes emits the path.
        wizard.set_project_path(str(draft))
        monkeypatch.setattr(
            ws.QMessageBox, "question",
            staticmethod(lambda *args, **kwargs: QMessageBox.StandardButton.No))
        emitted = []
        wizard.discard_draft_requested.connect(emitted.append)
        button.act_discard.trigger()
        assert emitted == []

        monkeypatch.setattr(
            ws.QMessageBox, "question",
            staticmethod(lambda *args, **kwargs: QMessageBox.StandardButton.Yes))
        button.act_discard.trigger()
        assert emitted == [str(draft)]
    finally:
        wizard.deleteLater()


def test_wizard_release_disables_handle_draft(qapp, tmp_path):
    wizard = _wizard(qapp)
    try:
        draft = tmp_path / "P001_MTK12345_NA_rev_1.0.0_Draft.yaml"
        draft.write_text("yaml_build: {}\n", encoding="utf-8")
        wizard.set_project_path(str(draft))
        assert wizard.draft_actions.isEnabled()
        wizard.model.mark_released()
        wizard._sync_visuals()
        assert wizard.draft_state() == "release"
        assert not wizard.draft_actions.isEnabled()
    finally:
        wizard.deleteLater()


def test_wizard_draft_actions_locked_while_run_active(qapp, tmp_path):
    wizard = _wizard(qapp)
    try:
        draft = tmp_path / "P001_MTK12345_NA_rev_1.0.0_Draft.yaml"
        draft.write_text("yaml_build: {}\n", encoding="utf-8")
        wizard.set_project_path(str(draft))
        assert wizard.draft_actions.isEnabled()
        wizard.set_run_active(True)
        assert not wizard.draft_actions.isEnabled()
        wizard.set_run_active(False)
        assert wizard.draft_actions.isEnabled()

        # Continue / Dismiss / Discard do nothing while the run is active.
        wizard.set_run_active(True)
        emitted = []
        wizard.discard_draft_requested.connect(emitted.append)
        wizard._continue_draft()
        wizard._dismiss_draft()
        wizard._discard_draft()
        assert emitted == []
        assert wizard.current == "design_input"
        assert not wizard.draft_actions.highlighted()
        # Unlocking the active-run gate restores the highlighted draft alert.
        wizard.set_run_active(False)
        assert wizard.draft_actions.isEnabled()
        assert wizard.draft_actions.highlighted() is True
    finally:
        wizard.deleteLater()


def test_mainwindow_discard_draft_deletes_and_resets(qapp, tmp_path,
                                                      monkeypatch):
    from mtkgui.main_window import MainWindow
    from mtkgui.permissions import ROLE_SUPERVISOR

    monkeypatch.setattr(app_paths, "work_dir", lambda: tmp_path)
    monkeypatch.setattr(store, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(store, "STATE_FILE",
                        tmp_path / "state" / "yamlbuild_state.json")
    monkeypatch.setenv("MTKGUI_PROJECTS_DIR", str(tmp_path / "projects"))
    window = MainWindow(role=ROLE_SUPERVISOR)
    try:
        try:
            window.equipment_page._host_detect_once = True
        except Exception:                    # noqa: BLE001 - best effort
            pass
        draft = tmp_path / "P001_MTK12345_NA_rev_1.0.0_Draft.yaml"
        draft.write_text("plan:\n  kind: draft\n  core_id: P001\n"
                         "  part_number: MTK12345\n", encoding="utf-8")
        window.yaml_build_page.model.set_params("design_input", {
            "product_id": "P001", "part_number": "MTK12345"})
        store.save_project_state("P001_MTK12345", {"saved_at": "now"})
        window._project_path = str(draft)
        window._yaml_wizard.set_project_path(str(draft))
        assert window._yaml_wizard.draft_actions.isEnabled()

        window._discard_yaml_draft(str(draft))
        qapp.processEvents()

        assert not draft.exists()
        assert window._project_path is None
        assert window._yaml_wizard.loaded_project_path() == ""
        assert window._yaml_wizard.draft_actions.state() == "none"
        assert not window._yaml_wizard.draft_actions.isEnabled()
        assert window._yaml_wizard.current == "design_input"
        assert (window.yaml_build_page.model.get_params("design_input") or {}
                ).get("product_id", "") in ("", None)
        assert store.load_project_state("P001_MTK12345") is None
    finally:
        window.close()
        window.deleteLater()