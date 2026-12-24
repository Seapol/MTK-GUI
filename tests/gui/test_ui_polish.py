# -*- coding: utf-8 -*-
"""M10-FIX2 - GUI polish regressions (F1..F7).

Offscreen Qt only: dialog sizes, default table column widths, the
console port combo policy, block-card minimums and the first-click tab
switch.  Rendering itself is verified manually (P2 checklist).
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.sharepoint_upload_dialog import (  # noqa: E402
    SharePointUploadDialog,
)
from mtkgui.gui.yamlbuild.block_flow import BlockCard  # noqa: E402
from mtkgui.gui.yamlbuild.blocks import BlockConfigDialog  # noqa: E402
from mtkgui.gui.yamlbuild.parse_nets import ParseNetsPanel  # noqa: E402
from mtkgui.main_window import MainWindow  # noqa: E402
from mtkgui.permissions import ROLE_SUPERVISOR  # noqa: E402
from mtkgui.widgets.multi_console import ChannelRow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


# ------------------------------------------------------------------ F2
def test_parsed_nets_default_column_widths(qapp):
    panel = ParseNetsPanel()
    try:
        assert [panel.table.columnWidth(i) for i in range(6)] == \
            [180, 240, 90, 90, 90, 90]
        assert panel.table.columnWidth(6) >= 100
        assert [panel.table_filtered.columnWidth(i) for i in range(2)] == \
            [300, 300]
        assert panel.table_filtered.columnWidth(2) >= 100
        # the empty-state header has no blank band on the right
        assert panel.table.horizontalHeader().stretchLastSection() is True
        assert panel.table_filtered.horizontalHeader().stretchLastSection() \
            is True
        # the empty table is sizeable, not force-stretched by a star column
        assert panel.table.horizontalHeader().sectionResizeMode(0) \
            == panel.table.horizontalHeader().ResizeMode.Interactive
    finally:
        panel.deleteLater()


# ------------------------------------------------------------------ F1
def test_parse_nets_dialog_initial_size(qapp):
    dlg = BlockConfigDialog("parse_ict", {})
    try:
        # M124: 1060 is the preferred width, clamped by fit_dialog to
        # the screen (92% / screen-70) - never wider than the screen
        avail = dlg.screen().availableGeometry().width()
        expect = max(420, min(1060, int(avail * 0.92), avail - 70))
        assert dlg.width() == expect
        # 2026-10-26 (fit_dialog): the height is clamped to the
        # screen's available area so the button row stays visible -
        # 780 on a tall screen, less on short / offscreen ones
        assert 0 < dlg.height() <= 780
        assert dlg.property("_dlg_enlarged") is True
        # min / max enabled on every config dialog (2026-10-26)
        assert dlg.windowFlags() & Qt.WindowType.WindowMaximizeButtonHint
        assert dlg.windowFlags() & Qt.WindowType.WindowMinimizeButtonHint
        assert dlg.nets_panel.table.minimumHeight() <= 120
        assert dlg.nets_panel.table.sizePolicy().verticalPolicy() \
            == dlg.nets_panel.table.sizePolicy().Policy.Expanding
        assert dlg.nets_panel.table_filtered.maximumHeight() <= 200
    finally:
        dlg.deleteLater()


# ------------------------------------------------------------------ F3
def test_design_input_dialog_is_compact(qapp):
    """M126: the size follows the CONTENT (the ICT / FCT blocks sit in
    two columns), so there is no hardcoded 600 px any more - the width is
    the panel's own minimum plus the frame, capped by the screen."""
    dlg = BlockConfigDialog("design_input", {})
    try:
        panel = dlg.panel
        content_w = max(panel.minimumSizeHint().width(),
                        panel.minimumSize().width())
        assert dlg.minimumWidth() == content_w + 40
        avail = dlg.screen().availableGeometry()
        expected_w = max(content_w + 40,
                         min(content_w + 60,
                             max(420, min(int(avail.width() * 0.92),
                                          avail.width() - 70))))
        assert dlg.width() == expected_w
        assert dlg.height() == 560
        assert dlg.property("_dlg_enlarged") is True
    finally:
        dlg.deleteLater()


# ------------------------------------------------------------------ F4
def test_sharepoint_dialog_is_bounded(qapp, tmp_path):
    dlg = SharePointUploadDialog(
        None, virtual=True, config_path=tmp_path / "cfg.json",
        state_dir=tmp_path / "state")
    try:
        avail = dlg.screen().availableGeometry()
        expect_w = min(960, max(420, min(int(avail.width() * 0.92),
                                          avail.width() - 70)))
        expect_h = min(620, max(300, avail.height() - 80))
        assert dlg.width() == expect_w
        assert dlg.height() == expect_h
        # 2026-10-26: the hard maximum size is gone so the dialog can
        # be maximized - fit_dialog keeps the default height and clamps
        # it to the screen instead
        assert dlg.maximumHeight() > 10000  # QWIDGETSIZE_MAX (no cap)
        assert dlg.windowFlags() & Qt.WindowType.WindowMaximizeButtonHint
        # long status lines wrap instead of inflating the size hint
        assert dlg.conn_status.wordWrap() is True
        assert dlg.signin_status.wordWrap() is True
    finally:
        dlg.deleteLater()


# ------------------------------------------------------------------ F5
def test_serial_port_combo_keeps_a_compact_bounded_width(qapp):
    """M68 supersedes M10-FIX2 F5: the closed combo is bounded (150-280),
    long device names stay reachable via the widened popup, and the
    trailing buttons render their text."""
    from PySide6.QtWidgets import QSizePolicy
    row = ChannelRow("ch1", "serial", "COM1", "#4caf50", {})
    try:
        assert row.combo_port.minimumWidth() == 150
        assert row.combo_port.maximumWidth() == 280
        assert row.combo_port.sizePolicy().horizontalPolicy() \
            != QSizePolicy.Policy.Expanding
        assert row.combo_baud.maximumWidth() == 100
        row.resize(900, 40)
        row.show()
        qapp.processEvents()
        assert row.combo_port.width() <= 280
        assert row.btn_config.text() == "Configure"
        assert row.btn_remove.text() == "Remove"
    finally:
        row.deleteLater()


# ------------------------------------------------------------------ F6
def test_block_cards_have_a_readable_minimum(qapp):
    from mtkgui.gui.yamlbuild.block_flow import WORKFLOW_DISPLAY_STAGES
    card = BlockCard(WORKFLOW_DISPLAY_STAGES[0], 0)
    try:
        assert card.minimumWidth() >= 120
    finally:
        card.deleteLater()


# ------------------------------------------------------------------ F7
def test_each_tab_switches_on_the_first_click(qapp):
    window = MainWindow(role=ROLE_SUPERVISOR)
    try:
        window.show()
        qapp.processEvents()
        bar = window.tabs.tabBar()
        pages = [window.workflow_page, window.equipment_page,
                 window._yaml_build_host]
        order = [2, 1, 0, 2]
        for index in order:
            if not bar.isTabVisible(index):
                continue
            QTest.mouseClick(bar, Qt.MouseButton.LeftButton,
                             pos=bar.tabRect(index).center())
            qapp.processEvents()
            assert window.tabs.currentIndex() == index
            assert window.tabs.currentWidget() is pages[index]
        # clicking the current tab is a harmless no-op
        window._on_tab_clicked(window.tabs.currentIndex())
        assert window.tabs.currentWidget() is pages[window.tabs.currentIndex()]
    finally:
        window.close()
        window.deleteLater()


# ----------------------------------------------------------------- m28
# Layout regression tests for ce158e3 ("bound dialog sizes"): the
# single-column FCT panel needed > 900 px height and the console popup
# had an unshrinkable 1200x800 minimum on 1366x768 screens.
FCT_DIALOG_YAML = """
fct_test_config:
  dut_type: linux
  console:
    enabled: true
    test_commands:
      - {name: Kernel check, channel: ser1, send: "uname -a",
        expect_pass: Linux}
  wifi:
    enabled: false
  bluetooth:
    enabled: false
"""


def test_fct_block_dialog_minimum_width_at_least_1100(qapp):
    """m28: the block-07 (fct_build) dialog keeps its >= 1100 px
    minimum width (the widened table layout from ce158e3)."""
    dlg = BlockConfigDialog(
        "fct_build", {"fct_test_config_yaml": FCT_DIALOG_YAML},
        apply_save_cb=lambda v: None)
    try:
        assert dlg.minimumSizeHint().width() >= 1100
        assert dlg.property("_dlg_enlarged") is True
    finally:
        dlg.deleteLater()


def test_console_popup_window_minimum_is_shrinkable(qapp):
    """m28: the console popup window minimum is (760, 480) so it stays
    resizable on 1366x768 laptop screens - the fixed 1200x800 minimum
    must not come back."""
    from mtkgui.widgets.console_widget import ConsoleWidget
    from mtkgui.widgets.multi_console import (ConsoleWindow, THEMES,
                                              theme_for)
    bg = "#101014"
    console = ConsoleWidget("m28", "M28 Console", "m28_log")
    win = ConsoleWindow("m28", "M28", "#c00", console,
                        THEMES[theme_for(bg)], bg)
    try:
        assert win.minimumWidth() == 760
        assert win.minimumHeight() == 480
    finally:
        win.deleteLater()
