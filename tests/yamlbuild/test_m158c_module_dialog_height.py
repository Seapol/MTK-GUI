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

from mtkgui.gui.yamlbuild.equipment_panel import (  # noqa: E402
    EquipmentConfigPanel,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_cards_keep_the_fv57_fixed_heights(qapp):
    panel = EquipmentConfigPanel()
    try:
        assert panel.ate_fixture_card.height() == 250
        assert panel.power_card.height() == 250
        assert panel.ict_card.height() == 354
    finally:
        panel.deleteLater()


def test_folded_bars_are_38_px_high(qapp):
    panel = EquipmentConfigPanel()
    try:
        assert panel.console_bar.header.height() == 38
        assert panel.networking_bar.header.height() == 38
    finally:
        panel.deleteLater()
