# -*- coding: utf-8 -*-
"""M185 B: Save Draft defines the discard point; Exit only discards after it.

Save Draft now refreshes the discard snapshot, so Exit throws away edits
made since the last save - not since the window opened.  A failed draft
write keeps the node window open and undoes the lock ``Lock & Next`` just
set.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import (QApplication, QDialog,  # noqa: E402
                               QLabel, QPushButton)

from mtkgui.gui.yamlbuild import steps_v2 as sv  # noqa: E402
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

VALID_DESIGN = {
    "part_number": "MTK12345", "product_id": "96317",
    "sw_version": "A", "hw_version": "B",
    "batch": "EVT (Proto-1)", "ict_block_enabled": "true",
}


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
    """Every draft write stays inside tmp_path; no busy dialog pops up."""
    import mtkgui.app_paths as app_paths
    from mtkgui.gui import progress_dialog
    monkeypatch.setattr(app_paths, "work_dir", lambda: tmp_path)
    monkeypatch.setattr(app_paths, "projects_dir",
                        lambda: tmp_path / "projects")
    monkeypatch.setattr(progress_dialog, "busy_progress",
                        lambda *a, **k: _NullBar())


def _wizard(qapp) -> YamlBuildWizard:
    wizard = YamlBuildWizard()
    wizard.resize(1000, 420)
    wizard.show()
    qapp.processEvents()
    return wizard


def _run_dialog(wizard: YamlBuildWizard, key: str, action=None,
                accepted: int = 0) -> QDialog:
    """Open *key*, run *action* inside the modal loop, return the dialog."""
    captured: dict = {}
    real_exec = QDialog.exec

    def fake_exec(dialog):
        captured["dlg"] = dialog
        if action is not None:
            action(dialog)
        return accepted

    QDialog.exec = fake_exec
    try:
        wizard._open_step_dialog(key)
    finally:
        QDialog.exec = real_exec
    return captured["dlg"]


def _button(dialog: QDialog, text: str) -> QPushButton:
    for button in dialog.findChildren(QPushButton):
        if button.text() == text:
            return button
    raise AssertionError(f"{text} button not found")


def _status_text(dialog: QDialog) -> str:
    for label in dialog.findChildren(QLabel):
        if label.text().startswith("Draft "):
            return label.text()
    return ""


def test_save_then_exit_keeps_the_saved_values(qapp, monkeypatch, tmp_path):
    """Exit after a Save Draft keeps the SAVED values, not the pre-window
    or the post-save edits, and the draft file on disk matches."""
    wizard = _wizard(qapp)
    try:
        panel = wizard._panels["design_input"]
        panel.set_values(VALID_DESIGN)
        monkeypatch.setattr(wizard, "_confirm_discard", lambda dlg: True)

        def act(dialog):
            panel.edit_product_id.setText("SAVED")
            _button(dialog, "Save Draft").click()
            panel.edit_product_id.setText("DISCARDED")
            _button(dialog, "Exit").click()

        _run_dialog(wizard, "design_input", act)

        assert (wizard.model.get_params("design_input")
                or {}).get("product_id") == "SAVED"
        assert panel.edit_product_id.text() == "SAVED"

        drafts = list(tmp_path.rglob("*.yaml"))
        assert drafts, "Save Draft must have written a draft file"
        on_disk = "".join(d.read_text(encoding="utf-8") for d in drafts)
        assert "SAVED" in on_disk
        assert "DISCARDED" not in on_disk
    finally:
        wizard.deleteLater()


def test_save_then_clean_exit_asks_nothing(qapp, monkeypatch):
    """After Save Draft with no further edits, Exit must not confirm."""
    wizard = _wizard(qapp)
    try:
        panel = wizard._panels["design_input"]
        panel.set_values(VALID_DESIGN)
        prompts: list = []
        monkeypatch.setattr(wizard, "_confirm_discard",
                            lambda dlg: prompts.append(True) or True)

        def act(dialog):
            panel.edit_product_id.setText("SAVED")
            _button(dialog, "Save Draft").click()
            _button(dialog, "Exit").click()

        _run_dialog(wizard, "design_input", act)
        assert prompts == [], "a clean exit after Save Draft must not ask"
    finally:
        wizard.deleteLater()


def test_failed_draft_write_keeps_the_dialog_open(qapp, monkeypatch):
    """A failed ``Lock & Next`` draft write leaves the window open, the
    node unlocked, and the status reporting ``Draft NOT saved:``."""
    wizard = _wizard(qapp)
    try:
        wizard._panels["design_input"].set_values(VALID_DESIGN)
        # Skip the real lock (it writes its own draft); Next will lock here
        # and then fail its own draft write.
        monkeypatch.setattr(wizard, "_check_and_lock",
                            lambda key, panel: (True, ""))

        def boom(model):
            raise OSError("disk full")

        monkeypatch.setattr(sv, "save_draft", boom)

        dialog = _run_dialog(wizard, "design_input")
        next_button = next(b for b in dialog.findChildren(QPushButton)
                           if b.text().startswith("Lock & Next"))
        next_button.click()

        assert dialog.result() != QDialog.DialogCode.Accepted
        assert not wizard.model.is_locked("design_input")
        assert _status_text(dialog).startswith("Draft NOT saved:")
    finally:
        wizard.deleteLater()
