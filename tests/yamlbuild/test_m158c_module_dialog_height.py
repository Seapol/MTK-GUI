# -*- coding: utf-8 -*-
"""M158c -> M188: node 04 cards keep their fixed single-screen geometry.

M158c originally sized the per-module dialogs from the built page layout
(no 1.5x enlargement, no 480 px minimum).  M188 removed the launcher, so
the retained property is the fixed FV-57 geometry: ATE FIXTURE / POWER at
250 px, ICT at 354 px, and the folded CONSOLE / NETWORKING bars at 38 px.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.station_panel import (  # noqa: E402
    StationResourcePanel,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_cards_keep_the_fv57_fixed_heights(qapp):
    panel = StationResourcePanel()
    try:
        # M208: 340 px floor, then the cards absorb the pane height
        assert panel.ate_fixture_card.minimumHeight() == 340
        assert panel.power_card.minimumHeight() == 340
        # M207: the ICT card now absorbs the free pane height, so the
        # retained property is its minimum (the FV-57 floor).
        assert panel.ict_card.minimumHeight() == 354
    finally:
        panel.deleteLater()


def test_folded_bars_are_38_px_high(qapp):
    panel = StationResourcePanel()
    try:
        assert panel.console_bar.header.height() == 38
        assert panel.networking_bar.header.height() == 38
    finally:
        panel.deleteLater()
