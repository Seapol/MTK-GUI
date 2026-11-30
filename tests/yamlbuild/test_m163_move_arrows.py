# -*- coding: utf-8 -*-
"""M163-D2: node 02 Move up / Move down controls.

The two arrow icons were drawn upside down (the painter flip applied to
geometry already written in y-down space), carried no words and sat 6 px
apart.  These tests measure the rendered glyph (not the source) and the
button contract.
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
    """Ink-weighted vertical centre (0 = top, 1 = bottom) of the glyph.

    A head at the top carries most of its ink in the upper half, so the
    centroid is a robust direction proof - independent of the
    antialiasing width of the stem.
    """
    pixmap = _arrow_icon(up=up).pixmap(QSize(40, 40))
    image = pixmap.toImage().convertToFormat(
        QImage.Format.Format_ARGB32)
    total = 0
    weighted = 0
    for y in range(image.height()):
        ink = sum(1 for x in range(image.width())
                  if image.pixelColor(x, y).alpha() > 128)
        total += ink
        weighted += ink * y
    assert total > 0, "the icon rendered nothing"
    return (weighted / total) / image.height()


def test_arrow_icon_up_points_up(qapp):
    up = _ink_centroid(up=True)
    down = _ink_centroid(up=False)
    assert up < 0.45, f"the up arrow's ink sits at {up:.2f} of the box"
    assert down > 0.55, f"the down arrow's ink sits at {down:.2f} of the box"


def _arrow_layout(panel: ParseNetsV2Panel):
    for layout in panel.findChildren(QVBoxLayout):
        if layout.indexOf(panel.btn_up) >= 0 \
                and layout.indexOf(panel.btn_down) >= 0:
            return layout
    return None


def test_move_buttons_carry_words_and_are_separated(qapp):
    panel = ParseNetsV2Panel()
    try:
        for button, text in ((panel.btn_up, "Move up"),
                             (panel.btn_down, "Move down")):
            assert button.toolButtonStyle() == \
                Qt.ToolButtonStyle.ToolButtonTextBesideIcon
            assert button.text() == text
            assert button.minimumWidth() >= 128
            assert button.minimumHeight() >= 38
            assert button.iconSize() == QSize(24, 24)
            assert button.toolTip() and button.accessibleName()
        layout = _arrow_layout(panel)
        assert layout is not None, "the two buttons are not in one column"
        assert layout.spacing() >= 16
    finally:
        panel.deleteLater()
