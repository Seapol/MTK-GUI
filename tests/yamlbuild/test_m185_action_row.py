# -*- coding: utf-8 -*-
"""M196: node action row regression after the custom Maximize removal.

Back / Next keep route-neutral captions, every node keeps one Help
control, and no node carries the retired ``⤢ Maximize`` button.  Native
macOS / Windows title-bar minimize and maximize hints stay enabled.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (QApplication, QDialog,  # noqa: E402
                               QPushButton)

from mtkgui.gui.yamlbuild import steps_v2 as sv  # noqa: E402
from mtkgui.gui.yamlbuild.wizard_shell import (  # noqa: E402
    BACK_BUTTON_NAME,
    HELP_BUTTON_NAME,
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
        design = _open_dialog(wizard, "design_input")
        nxt = next(b for b in design.findChildren(QPushButton)
                   if b.text().startswith("Lock & Next"))
        assert nxt.text() == "Lock & Next  →"
        assert _button(design, BACK_BUTTON_NAME) is None

        firmware = _open_dialog(wizard, "firmware")
        back = _button(firmware, BACK_BUTTON_NAME)
        assert back is not None
        assert back.text() == "← Back"
        nxt = next(b for b in firmware.findChildren(QPushButton)
                   if b.text().startswith("Lock & Next"))
        assert nxt.text() == "Lock & Next  →"
    finally:
        wizard.deleteLater()


def test_every_node_has_help_and_no_custom_maximize(qapp):
    """All seven nodes carry one Help and zero custom Maximize controls."""
    wizard = _wizard(qapp)
    try:
        for key in sv.STEP_KEYS:
            dialog = _open_dialog(wizard, key)
            help_btn = _button(dialog, HELP_BUTTON_NAME)
            assert help_btn is not None, key
            assert _button(dialog, "nodeMaximizeButton") is None, key
            assert not any(b.text().startswith("⤢") for b in
                           dialog.findChildren(QPushButton)), key
    finally:
        wizard.deleteLater()


def test_node_dialog_keeps_native_min_max_hints(qapp):
    """The node dialog uses the native title bar, not a custom control."""
    wizard = _wizard(qapp)
    try:
        dialog = _open_dialog(wizard, "design_input")
        flags = dialog.windowFlags()
        assert flags & Qt.WindowType.WindowMinimizeButtonHint
        assert flags & Qt.WindowType.WindowMaximizeButtonHint
        assert dialog.isSizeGripEnabled()
    finally:
        wizard.deleteLater()
