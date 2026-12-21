# -*- coding: utf-8 -*-
"""M271: top-level workspace tabs use the stage-tab fixed geometry and palette.

``Test Work Flow``, ``Equipment`` and ``Yaml Build`` are one fixed-width
row (220 x 40 px) on every theme, filled with the same light-blue
``@tab_bg`` / ``@tab_bg_sel`` tokens as the ICT / FCT stage tabs.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.main_window import (  # noqa: E402
    MAIN_TAB_HEIGHT,
    MAIN_TAB_WIDTH,
    MainTabBar,
    MainWindow,
)
from mtkgui.permissions import ROLE_SUPERVISOR  # noqa: E402
from mtkgui.style import _WORKFLOW_TAB_BG, build_qss  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_main_tabs_have_fixed_width_and_share_stage_palette(qapp):
    window = MainWindow(role=ROLE_SUPERVISOR)
    try:
        # no station probe/thread during an offscreen layout test
        try:
            window.equipment_page._host_detect_once = True
        except Exception:                    # noqa: BLE001 - best effort
            pass
        window.show()
        qapp.processEvents()
        bar = window.tabs.tabBar()
        assert window.tabs.objectName() == "mainTabs"
        assert isinstance(bar, MainTabBar)
        assert MAIN_TAB_WIDTH == 220
        assert MAIN_TAB_HEIGHT == 40
        labels = [window.tabs.tabText(i)
                  for i in range(window.tabs.count())]
        assert labels == ["Test Work Flow", "Equipment", "Yaml Build"]
        for i in range(window.tabs.count()):
            assert bar.isTabVisible(i)
            rect = bar.tabRect(i)
            assert rect.width() == MAIN_TAB_WIDTH
            assert rect.height() == MAIN_TAB_HEIGHT
        # the wider cells did not change first-click switching
        for index in (1, 2, 0):
            QTest.mouseClick(bar, Qt.MouseButton.LeftButton,
                             pos=bar.tabRect(index).center())
            qapp.processEvents()
            assert window.tabs.currentIndex() == index
    finally:
        window.close()
        window.deleteLater()


@pytest.mark.parametrize("theme", sorted(_WORKFLOW_TAB_BG))
def test_main_tab_qss_reuses_stage_light_blue_tokens(theme):
    bg, bg_sel = _WORKFLOW_TAB_BG[theme]
    qss = build_qss(theme)
    base = qss.split("QTabWidget#mainTabs QTabBar::tab {", 1)[1].split("}", 1)[0]
    selected = qss.split(
        "QTabWidget#mainTabs QTabBar::tab:selected {", 1)[1].split("}", 1)[0]
    assert f"background-color: {bg};" in base
    assert "min-width: 220px;" in base
    assert "max-width: 220px;" in base
    assert "min-height: 40px;" in base
    assert "max-height: 40px;" in base
    assert f"background-color: {bg_sel};" in selected