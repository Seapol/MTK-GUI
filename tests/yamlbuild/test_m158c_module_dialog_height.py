# -*- coding: utf-8 -*-
"""M158c -> M168: node 04 module dialogs size to their page content.

The power dialog's natural hint was 374x746, but the app-wide dialog
centerer enlarged every dialog to 1.5x on first show (561x1119), leaving
~400 px of dead space under ``PSU settings``.  M168 moved the height to
the BUILT dialog layout (wrapped labels + grids counted), so this test
now measures against that layout instead of the old ``content + 130``
formula.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.equipment_panel import (  # noqa: E402
    EquipmentConfigPanel,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _layout_h(dialog) -> int:
    layout = dialog.layout()
    return max(layout.sizeHint().height(),
               layout.minimumSize().height())


def test_module_dialog_height_tracks_page_content(qapp):
    panel = EquipmentConfigPanel()
    try:
        panel.btn_check.click()
        for key in ("power", "fixture", "periph"):
            dialog = panel.open_module(key)
            hint = _layout_h(dialog)
            # M168: the built layout drives the height - no 1.5x
            # enlargement, no 480 px minimum cap
            assert dialog.height() >= hint, (key, dialog.height(), hint)
            assert dialog.height() <= hint + 8, (key, dialog.height(), hint)
            dialog.close()
    finally:
        panel.deleteLater()


def test_module_dialogs_are_not_enlarged_by_the_centerer(qapp):
    from mtkgui.main_window import DialogCenterer
    centerer = DialogCenterer(qapp)
    qapp.installEventFilter(centerer)
    panel = EquipmentConfigPanel()
    try:
        panel.btn_check.click()
        dialog = panel.open_module("power")
        hint = _layout_h(dialog)
        qapp.processEvents()
        assert dialog.height() <= hint + 8
        assert dialog.property("_dlg_enlarged") is None
        dialog.close()
    finally:
        qapp.removeEventFilter(centerer)
        panel.deleteLater()
