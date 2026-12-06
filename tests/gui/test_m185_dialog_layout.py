# -*- coding: utf-8 -*-
"""M185 E: the seven node dialogs pass the layout audit at 1440x900.

The wizard's own ``screen()`` is replaced with a 1440x900 fake screen so
the offscreen platform's 800x800 default cannot clamp every dialog into
false "clipping".  Each node dialog is opened with ``QDialog.exec`` stubbed
so the sweep runs against a real, shown dialog.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractScrollArea,
    QApplication,
    QDialog,
    QPushButton,
)

from mtkgui.gui import layout_audit  # noqa: E402
from mtkgui.gui.layout_audit import audit_widget  # noqa: E402
from mtkgui.gui.layout_audit_known_issues import is_whitelisted  # noqa: E402
from mtkgui.gui.yamlbuild import steps_v2 as sv  # noqa: E402
from mtkgui.gui.yamlbuild.wizard_shell import (  # noqa: E402
    MAXIMIZE_BUTTON_NAME,
    YamlBuildWizard,
)


class _Screen:
    """A fake QScreen whose available geometry is a fixed rectangle."""

    def __init__(self, width: int, height: int) -> None:
        self._rect = QRect(0, 0, width, height)

    def availableGeometry(self) -> QRect:
        return self._rect


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _wizard(qapp) -> YamlBuildWizard:
    wizard = YamlBuildWizard()
    wizard.resize(1000, 420)
    wizard.show()
    qapp.processEvents()
    return wizard


def _open_and_audit(wizard: YamlBuildWizard, qapp, key: str) -> dict:
    """Open *key* with ``exec`` stubbed, audit the shown dialog, return
    the captured dialog and its audit issues."""
    captured: dict = {}
    real_exec = QDialog.exec

    def fake_exec(dlg):
        dlg.show()
        qapp.processEvents()
        captured["dlg"] = dlg
        captured["issues"] = audit_widget(dlg)
        dlg.reject()
        return 0

    QDialog.exec = fake_exec
    try:
        wizard._open_step_dialog(key)
    finally:
        QDialog.exec = real_exec
    return captured


def _new_issues(issues) -> list:
    return [issue for issue in issues if not is_whitelisted(issue)]


def _maximize_button(dialog: QDialog) -> QPushButton:
    for button in dialog.findChildren(QPushButton):
        if button.objectName() == MAXIMIZE_BUTTON_NAME:
            return button
    raise AssertionError("nodeMaximizeButton not found")


def test_seven_node_dialogs_fit_at_1440x900(qapp, monkeypatch):
    """All seven nodes audit clean at 1440x900 - no unwhitelisted issue."""
    wizard = _wizard(qapp)
    monkeypatch.setattr(wizard, "screen", lambda: _Screen(1440, 900))
    try:
        for key in sv.STEP_KEYS:
            captured = _open_and_audit(wizard, qapp, key)
            issues = _new_issues(captured["issues"])
            assert issues == [], (
                f"{key}: {len(issues)} layout issue(s) not in the "
                "known-issues whitelist\n"
                + "\n".join(str(issue) for issue in issues))
    finally:
        wizard.deleteLater()


def test_maximize_keeps_the_dialog_on_screen(qapp, monkeypatch):
    """Maximize fills the screen and Restore returns to the computed size."""
    wizard = _wizard(qapp)
    monkeypatch.setattr(wizard, "screen", lambda: _Screen(1440, 900))
    try:
        captured: dict = {}
        real_exec = QDialog.exec

        def fake_exec(dlg):
            dlg.show()
            qapp.processEvents()
            captured["dlg"] = dlg
            button = _maximize_button(dlg)
            button.click()
            qapp.processEvents()
            captured["maximized"] = dlg.isMaximized()
            captured["caption_after"] = button.text()
            captured["geometry"] = dlg.geometry()
            button.click()
            qapp.processEvents()
            captured["caption_restored"] = button.text()
            dlg.reject()
            return 0

        QDialog.exec = fake_exec
        try:
            wizard._open_step_dialog("equipment")
        finally:
            QDialog.exec = real_exec

        assert captured["maximized"] is True
        assert captured["caption_after"] == "⤢ Restore"
        assert captured["caption_restored"] == "⤢ Maximize"
        screen_rect = QRect(0, 0, 1440, 900)
        assert screen_rect.contains(captured["geometry"]), (
            f"dialog {captured['geometry']} escaped the screen {screen_rect}")
    finally:
        wizard.deleteLater()


def test_small_viewport_never_shows_a_horizontal_scrollbar(qapp, monkeypatch):
    """Nodes 04 and 07 at 1366x768 keep their horizontal scrollbar hidden."""
    wizard = _wizard(qapp)
    monkeypatch.setattr(wizard, "screen", lambda: _Screen(1366, 768))
    try:
        for key in ("equipment", "apply_save"):
            captured = _open_and_audit(wizard, qapp, key)
            dlg = captured["dlg"]
            areas = dlg.findChildren(QAbstractScrollArea)
            assert areas, f"{key}: no scroll area in the dialog"
            assert not areas[0].horizontalScrollBar().isVisible(), (
                f"{key}: the first scroll area shows a horizontal scrollbar")
    finally:
        wizard.deleteLater()
