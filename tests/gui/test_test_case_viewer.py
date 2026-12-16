# -*- coding: utf-8 -*-
"""M12 / M254e: detachable Test Case Viewer - four read-only tabs.

Covers the tab contract, the snapshot per tab, live mirroring (text +
verdict colours + EN state), the read-only guarantees, close / reopen,
the current-step follower and the FCT detail toggle.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QTableWidget,
    QToolButton,
)

from mtkgui.gui.test_case_viewer import (  # noqa: E402
    DAQ_HEADERS,
    FCT_HEADERS,
    ICT_HEADERS,
)
from mtkgui.style import saved_theme  # noqa: E402
from mtkgui.test_workflow_page import TestWorkFlowPage  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def page(qapp):
    w = TestWorkFlowPage()
    w.resize(1200, 900)
    w.show()
    qapp.processEvents()
    yield w
    if w._case_viewer is not None:
        w._case_viewer.close()
        w._case_viewer = None
    w.close()
    w.deleteLater()


def _open(page, qapp):
    page.open_test_case_viewer()
    viewer = page._case_viewer
    qapp.processEvents()
    return viewer


# --------------------------------------------------------------- open
def test_button_opens_four_tab_viewer(page, qapp):
    # M19f: a checkbox on the right of the page title, ON by default;
    # it arms the auto-open at each Run (open_test_case_viewer is the
    # entry the Run path calls)
    assert page.chk_case_viewer.text() == "Test Case Viewer"
    assert page.chk_case_viewer.isChecked()
    assert page.chk_case_viewer.toolTip() == \
        "Auto-open the ICT/FCT case viewer at each Run start and " \
        "close it when the Run finishes"
    viewer = _open(page, qapp)
    assert viewer is not None and viewer.isVisible()
    assert viewer.windowTitle() == "Test Case Viewer"
    assert not viewer.isModal()
    assert viewer.minimumWidth() == 760
    assert viewer.minimumHeight() == 440
    # four tabs, plain labels, ICT first
    assert [viewer.tabs.tabText(i) for i in range(viewer.tabs.count())] == \
        ["ICT", "DAQ", "FCT", "Console"]
    assert viewer.tabs.currentWidget() is viewer.ict_table
    # three read-only tables + the console snapshot
    tables = viewer.findChildren(QTableWidget)
    assert len(tables) == 3
    for table in tables:
        assert table.wordWrap() is False
    assert [viewer.ict_table.horizontalHeaderItem(c).text()
            for c in range(viewer.ict_table.columnCount())] == ICT_HEADERS
    assert [viewer.fct_table.horizontalHeaderItem(c).text()
            for c in range(viewer.fct_table.columnCount())] == FCT_HEADERS
    assert [viewer.daq_table.horizontalHeaderItem(c).text()
            for c in range(viewer.daq_table.columnCount())] == DAQ_HEADERS


# ------------------------------------------------------------ snapshot
def test_ict_tab_mirrors_the_page_table(page, qapp):
    viewer = _open(page, qapp)
    t, ict = viewer.ict_table, page.ict
    assert t.rowCount() == ict.rowCount()
    for r in range(ict.rowCount()):
        assert t.item(r, 0).text() == ict.item(r, 0).text()
        assert t.item(r, 1).text() == ict.item(r, 1).text()
        assert t.item(r, 2).checkState() == ict.item(r, 2).checkState()
        for col in range(3, 8):
            assert t.item(r, col).text() == ict.item(r, col).text(), (r, col)


def test_fct_tab_mirrors_seven_columns(page, qapp):
    viewer = _open(page, qapp)
    t, fct = viewer.fct_table, page.fct
    assert t.rowCount() == len(page.fct_rows)
    for r in range(len(page.fct_rows)):
        page_row = page._fct_row(r)
        assert t.item(r, 0).text() == fct.item(page_row, 0).text()
        assert t.item(r, 2).text() == fct.item(page_row, 2).text()
        assert t.item(r, 3).text() == fct.item(page_row, 3).text()
        assert t.item(r, 4).checkState() == \
            fct.item(page_row, 4).checkState()
        assert t.item(r, 5).text() == fct.item(page_row, 5).text()
        assert t.item(r, 6).text() == fct.item(page_row, 6).text()
        # the triangle column is the viewer's own toggle
        toggle = t.cellWidget(r, 1)
        assert isinstance(toggle, QToolButton)


def test_fct_triangle_opens_a_read_only_detail_row(page, qapp):
    from PySide6.QtWidgets import QLabel
    viewer = _open(page, qapp)
    t = viewer.fct_table
    before = t.rowCount()
    t.cellWidget(0, 1).click()
    qapp.processEvents()
    assert t.rowCount() == before + 1
    assert t.columnSpan(1, 0) == len(FCT_HEADERS)
    detail = t.cellWidget(1, 0)
    assert detail is not None
    labels = detail.findChildren(QLabel)
    assert labels and labels[0].text().startswith("kind: ")
    assert "op_params:" in labels[0].text()
    # clicking again removes it (the toggle is rebuilt by the refresh)
    t.cellWidget(0, 1).click()
    qapp.processEvents()
    assert t.rowCount() == before


def test_daq_tab_is_not_empty_when_rails_exist(page, qapp):
    page.set_rails([("VDD_1V8", "#3b7dd8", 1.8, 0.0),
                    ("VDD_3V3", "#d8833b", 3.3, 0.1)])
    viewer = _open(page, qapp)
    t = viewer.daq_table
    assert t.rowCount() == 2
    assert t.item(0, 0).text() == "VDD_1V8"
    assert t.item(0, 1).text() == "1.800"
    assert t.item(0, 3).text() == "no capture"
    assert t.item(1, 0).text() == "VDD_3V3"


def test_console_tab_concatenates_the_channels(page, qapp):
    mc = page.multi_console
    mc.channels["ser1"]["console"].view.setPlainText("boot log line")
    viewer = _open(page, qapp)
    text = viewer.console_view.toPlainText()
    assert "===== SER1 =====" in text
    assert "boot log line" in text
    assert viewer.console_view.isReadOnly()


def test_live_mirror_of_result_text_and_colour(page, qapp):
    viewer = _open(page, qapp)
    page._set_status(page.ict, 1, 7, "PASS")
    qapp.processEvents()
    QTest.qWait(80)                      # throttled refresh (40 ms)
    assert viewer.ict_table.item(1, 7).text() == "PASS"
    src = page.ict.item(1, 7)
    assert viewer.ict_table.item(1, 7).foreground().color() \
        == src.foreground().color()


def test_en_mirrored_and_not_toggleable(page, qapp):
    viewer = _open(page, qapp)
    page.ict_enables[0] = False
    page._ict_edit_guard = False
    page.ict.item(0, 2).setCheckState(Qt.CheckState.Unchecked)
    qapp.processEvents()
    QTest.qWait(80)
    table = viewer.ict_table
    assert table.item(0, 2).checkState() == Qt.CheckState.Unchecked
    # strictly read-only
    for mirror in (viewer.ict_table, viewer.fct_table):
        assert mirror.editTriggers() == \
            QTableWidget.EditTrigger.NoEditTriggers
        assert mirror.contextMenuPolicy() != \
            Qt.ContextMenuPolicy.CustomContextMenu
    en = table.item(0, 2)
    assert not (en.flags() & Qt.ItemFlag.ItemIsUserCheckable)
    rect = table.visualItemRect(en)
    QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton,
                     pos=rect.center())
    qapp.processEvents()
    assert table.item(0, 2).checkState() == Qt.CheckState.Unchecked


def test_close_and_reopen_takes_fresh_snapshot(page, qapp):
    viewer = _open(page, qapp)
    page._set_status(page.ict, 1, 7, "PASS")
    qapp.processEvents()
    QTest.qWait(80)
    assert viewer.ict_table.item(1, 7).text() == "PASS"
    viewer.close()
    qapp.processEvents()
    # run update while the viewer is closed: no live mirror expected
    page._set_status(page.ict, 1, 7, "FAIL")
    assert viewer.ict_table.item(1, 7).text() == "PASS"
    page.open_test_case_viewer()
    qapp.processEvents()
    assert page._case_viewer is viewer        # same instance, fresh data
    assert viewer.ict_table.item(1, 7).text() == "FAIL"


# ---------------------------------------------------------- follow run
def test_highlight_step_ict_moves_cursor_and_marks_row(page, qapp):
    viewer = _open(page, qapp)
    viewer.resize(760, 440)
    qapp.processEvents()
    page._highlight_step("ict", 3)
    qapp.processEvents()
    assert viewer.ict_table.currentRow() == 3
    hl = QColor("#4a4020" if saved_theme() == "Dark" else "#ffe9a8")
    assert viewer.ict_table.item(3, 0).background().color() == hl
    # strong cue: bold Test / Operation cell
    assert viewer.ict_table.item(3, 1).font().bold()
    # moving on clears the previous row
    page._highlight_step("ict", 0)
    qapp.processEvents()
    assert viewer.ict_table.currentRow() == 0
    assert viewer.ict_table.item(3, 1).font().bold() is False \
        or viewer.ict_table.item(3, 0).background().color() != hl


def test_highlight_step_fct_switches_tab_and_scrolls(page, qapp):
    viewer = _open(page, qapp)
    viewer.resize(760, 440)
    qapp.processEvents()
    assert viewer.tabs.currentWidget() is viewer.ict_table
    viewer.tabs.setCurrentWidget(viewer.fct_table)
    viewer.fct_table.verticalScrollBar().setValue(0)
    qapp.processEvents()
    page._highlight_step("fct", 6)      # last row
    qapp.processEvents()
    assert viewer.tabs.currentWidget() is viewer.fct_table
    assert viewer.fct_table.currentRow() == 6
    # the row is scrolled into the viewport (7 rows may already fit)
    rect = viewer.fct_table.visualItemRect(
        viewer.fct_table.item(6, 0))
    vp = viewer.fct_table.viewport().rect()
    assert rect.isValid()
    assert vp.top() <= rect.top() and rect.bottom() <= vp.bottom()


def test_embedded_tables_untouched(page, qapp):
    """No regression: embedded construction / widths / row counts."""
    _open(page, qapp)
    assert page.ict.columnCount() == 8
    assert page.fct.columnCount() == 7
    page.fct.item(0, 6).setText("Virtual PASS")
    qapp.processEvents()
    QTest.qWait(80)
    assert page._case_viewer.fct_table.item(0, 6).text() == "Virtual PASS"
