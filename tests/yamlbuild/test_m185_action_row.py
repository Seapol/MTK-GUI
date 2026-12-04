# -*- coding: utf-8 -*-
"""M185 A: the node action row shows plain navigation labels and a
Maximize control.

Back / Next drop the node name (the successor is not a constant when a
plan skips 03 / 06 or 02 / 05), and every node gains a Maximize control
next to Help that toggles between ``⤢ Maximize`` and ``⤢ Restore``.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import (QApplication, QDialog,  # noqa: E402
                               QPushButton)

from mtkgui.gui.yamlbuild import steps_v2 as sv  # noqa: E402
from mtkgui.gui.yamlbuild.wizard_shell import (  # noqa: E402
    BACK_BUTTON_NAME,
    HELP_BUTTON_NAME,
    MAXIMIZE_BUTTON_NAME,
    YamlBuildWizard,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _wizard(qapp) -> YamlBuildWizard:
    wizard = YamlBuildWizard()
    wizard.resize(1000, 420)
    wizard.show()
    qapp.processEvents()
    return wizard


def _open_dialog(wizard: YamlBuildWizard, key: str) -> QDialog:
    """Capture the node dialog without entering a nested event loop."""
    captured: dict[str, QDialog] = {}
    real_exec = QDialog.exec

    def fake_exec(dialog):
        captured["dlg"] = dialog
        return 0

    QDialog.exec = fake_exec
    try:
        wizard._open_step_dialog(key)
    finally:
        QDialog.exec = real_exec
    return captured["dlg"]


def _button(dialog: QDialog, name: str) -> QPushButton | None:
    for button in dialog.findChildren(QPushButton):
        if button.objectName() == name:
            return button
    return None


def test_back_and_next_carry_no_node_name(qapp):
    """Back is ``← Back`` and Next is ``Lock & Next  →`` - no node name."""
    wizard = _wizard(qapp)
    try:
        # node 01: Next only (it has no predecessor)
        design = _open_dialog(wizard, "design_input")
        nxt = next(b for b in design.findChildren(QPushButton)
                   if b.text().startswith("Lock & Next"))
        assert nxt.text() == "Lock & Next  →"
        assert _button(design, BACK_BUTTON_NAME) is None

        # node 03: both Back and Next carry the plain captions
        firmware = _open_dialog(wizard, "firmware")
        back = _button(firmware, BACK_BUTTON_NAME)
        assert back is not None
        assert back.text() == "← Back"
        nxt = next(b for b in firmware.findChildren(QPushButton)
                   if b.text().startswith("Lock & Next"))
        assert nxt.text() == "Lock & Next  →"
    finally:
        wizard.deleteLater()


def test_every_node_has_help_and_maximize(qapp):
    """All seven nodes carry one Help and one Maximize control."""
    wizard = _wizard(qapp)
    try:
        for key in sv.STEP_KEYS:
            dialog = _open_dialog(wizard, key)
            help_btn = _button(dialog, HELP_BUTTON_NAME)
            assert help_btn is not None, key
            max_btn = _button(dialog, MAXIMIZE_BUTTON_NAME)
            assert max_btn is not None, key
            assert max_btn.text() == "⤢ Maximize", key
    finally:
        wizard.deleteLater()


def test_maximize_toggles_caption(qapp, monkeypatch):
    """Maximize flips the caption Maximize -> Restore -> Maximize."""
    wizard = _wizard(qapp)
    try:
        dialog = _open_dialog(wizard, "design_input")
        button = _button(dialog, MAXIMIZE_BUTTON_NAME)
        assert button.text() == "⤢ Maximize"

        state = {"maximized": False}

        def is_maximized(_dlg):
            return state["maximized"]

        def show_maximized(_dlg):
            state["maximized"] = True

        def show_normal(_dlg):
            state["maximized"] = False

        monkeypatch.setattr(QDialog, "isMaximized", is_maximized)
        monkeypatch.setattr(QDialog, "showMaximized", show_maximized)
        monkeypatch.setattr(QDialog, "showNormal", show_normal)

        button.click()
        assert button.text() == "⤢ Restore"
        button.click()
        assert button.text() == "⤢ Maximize"
    finally:
        wizard.deleteLater()
