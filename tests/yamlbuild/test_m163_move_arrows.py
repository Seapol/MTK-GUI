# -*- coding: utf-8 -*-
"""Node 02 arrow controls: compact, icon-only, disabled without selection.

The 2026-12-08 concept replaces the wide "Move up" / "Move down" text
buttons with a 42×34 px arrow rail between the left stack and Other.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QSize, Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QVBoxLayout  # noqa: E402

from mtkgui.gui.yamlbuild.parse_nets_v2_panel import (  # noqa: E402
    ParseNetsV2Panel,
    _arrow_icon,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _ink_centroid(up: bool) -> float:
    pixmap = _arrow_icon(up=up).pixmap(QSize(40, 40))
    image = pixmap.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    total = weighted = 0
    for y in range(image.height()):
        ink = sum(1 for x in range(image.width())
                  if image.pixelColor(x, y).alpha() > 128)
        total += ink
        weighted += ink * y
    assert total > 0
    return (weighted / total) / image.height()


def test_arrow_icon_up_points_up(qapp):
    up = _ink_centroid(up=True)
    down = _ink_centroid(up=False)
    assert up < 0.45
    assert down > 0.55


def _arrow_layout(panel: ParseNetsV2Panel):
    for layout in panel.findChildren(QVBoxLayout):
        if layout.indexOf(panel.btn_up) >= 0 \
                and layout.indexOf(panel.btn_down) >= 0:
            return layout
    return None


def test_move_buttons_are_compact_arrows(qapp):
    panel = ParseNetsV2Panel()
    try:
        for button in (panel.btn_up, panel.btn_down):
            assert button.toolButtonStyle() == \
                Qt.ToolButtonStyle.ToolButtonTextBesideIcon
            assert button.text() == ""
            assert button.width() == 42
            assert button.height() == 34
            assert button.iconSize() == QSize(18, 18)
            assert button.toolTip() and button.accessibleName()
            assert button.isEnabled() is False
        layout = _arrow_layout(panel)
        assert layout is not None
        assert layout.spacing() >= 10
    finally:
        panel.deleteLater()
