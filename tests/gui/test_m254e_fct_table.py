# -*- coding: utf-8 -*-
"""M254e (ISSUE-15): the FCT table has 7 columns and a detail row.

``# / ▸ / Test / What it tests / EN / Duration (s) / Result`` - the EN
checkbox moved to column 4 and every row can open a read-only block with
the full step configuration.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QLabel,
    QToolButton,
)

from mtkgui.test_workflow_page import (  # noqa: E402
    FCT_HEADERS,
    TestWorkFlowPage,
)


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
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _cases(kinds):
    """Realistic FCT cases (message / CLI / flash kinds)."""
    cases = []
    for index, kind in enumerate(kinds):
        step = {"name": f"case {index}", "category": "Console",
                "type": "serial", "channel": "ser1",
                "command": f"echo {index}", "expect_pass": ["OK"],
                "timeout_s": 5.0}
        cases.append({
            "name": f"{kind} case {index}",
            "kind": kind,
            "wait_ms": 100,
            "timeout_ms": 5000,
            "enable": True,
            "op_params": {"fct_step": step},
        })
    return cases


def test_headers_are_exact(page):
    assert [page.fct.horizontalHeaderItem(c).text()
            for c in range(page.fct.columnCount())] == list(FCT_HEADERS)
    assert page.fct.columnCount() == 7


def test_en_is_column_four_and_toggles_the_list(page):
    page.fct_enables = [True] * len(page.fct_rows)
    page._fill_fct_all()
    en = page.fct.item(0, 4)
    assert en is not None
    assert en.checkState() == Qt.CheckState.Checked
    page.fct.item(0, 4).setCheckState(Qt.CheckState.Unchecked)
    assert page.fct_enables[0] is False
    assert page.fct.item(0, 2).text() == page.fct_rows[0]


def test_what_it_tests_is_never_empty(page):
    page.load_fct_cases(_cases(["MessageOK", "Console_cli", "MessageGoStop",
                                "Wifi_Scan", "op"]))
    for r in range(len(page.fct_rows)):
        text = page._fct_what_it_tests(r)
        assert text and text.strip(), r
        # the cell mirrors the helper and keeps the full text as tooltip
        cell = page.fct.item(page._fct_row(r), 3)
        assert cell.text() == text
        assert cell.toolTip() == text
    assert "console" in page._fct_what_it_tests(1)


def test_what_it_tests_falls_back_to_the_kind_label(page):
    page.load_fct_cases([{"name": "Bare", "kind": "MessageYesNo",
                          "enable": True, "op_params": None}])
    assert page._fct_what_it_tests(0) == "operator yes / no"


def test_triangle_toggles_a_spanned_read_only_detail_row(page, qapp):
    before = page.fct.rowCount()
    toggle = page.fct.cellWidget(0, 1)
    assert isinstance(toggle, QToolButton)
    assert toggle.text() == "▸"
    toggle.click()
    qapp.processEvents()
    assert page._fct_expanded == {0}
    assert page.fct.rowCount() == before + 1
    assert page.fct.columnSpan(1, 0) == len(FCT_HEADERS)
    detail = page.fct.cellWidget(1, 0)
    labels = detail.findChildren(QLabel)
    assert labels and labels[0].text().startswith("kind: ")
    assert "op_params:" in labels[0].text()
    assert labels[0].textInteractionFlags() & \
        Qt.TextInteractionFlag.TextSelectableByMouse
    # the toggle now reads expanded; a second click removes the row
    assert page.fct.cellWidget(0, 1).text() == "▾"
    page.fct.cellWidget(0, 1).click()
    qapp.processEvents()
    assert page._fct_expanded == set()
    assert page.fct.rowCount() == before


def test_detail_rows_do_not_shift_the_result_columns(page, qapp):
    """A run result must still land on its own case row (detail open)."""
    page._toggle_fct_details(0)
    page.fct.setRowCount(page.fct.rowCount())      # sanity: rebuild kept
    table_row = page._fct_row(1)
    assert table_row == 2                          # one detail row above
    page._render_step("fct", 1, "PASS", None, 1.25)
    assert page.fct.item(table_row, 6).text() == "PASS"
    assert page.fct.item(table_row, 5).text() == "1.25"
    assert page.fct.item(page._fct_row(0), 6).text() == "Pending"


def test_fill_fct_row_writes_duration_and_result_columns(page):
    page._render_step("fct", 0, "FAIL", None, 0.5)
    row = page._fct_row(0)
    assert page.fct.item(row, 6).text() == "FAIL"
    assert page.fct.item(row, 5).text() == "0.50"


def test_reload_and_reset_keep_everything_collapsed(page):
    page._toggle_fct_details(2)
    page.load_fct_cases(_cases(["MessageOK", "Console_cli"]))
    assert page._fct_expanded == set()
    assert page.fct.rowCount() == 2
    page._toggle_fct_details(1)
    page._reset_fct_results()
    assert page.fct.item(0, 5).text() == "--"
    assert page.fct.item(0, 6).text() == "Pending"


def test_result_column_stays_wide_enough_for_virtual_fail(page):
    """Result column is Fixed and wide enough for the longest verdict."""
    from PySide6.QtWidgets import QHeaderView
    assert page.fct.horizontalHeader().sectionResizeMode(6) == \
        QHeaderView.ResizeMode.Fixed
    metrics = page.fct.fontMetrics()
    needed = metrics.horizontalAdvance("VIRTUAL FAIL") + 44
    assert page.fct.columnWidth(6) >= max(132, needed)


def test_what_it_tests_is_derived_from_source_step_fields(page):
    """The summary comes from Node 6 fields, not a hard-coded label."""
    step = {
        "name": "Wi-Fi Ping", "category": "Wi-Fi", "type": "fct_rf",
        "channel": "", "command": "", "expect_pass": [],
        "params": {"tool_family": "wifi", "fct_rf": {
            "mode": "full_stack", "ssid": "Lab-5G",
            "ap_ip": "10.0.0.1", "ping_count": 7, "any_reply": True}},
    }
    page.load_fct_cases([{
        "name": "Ping case", "kind": "op", "enable": True,
        "op_params": {"fct_step": step},
    }])
    text = page._fct_what_it_tests(0)
    assert "Lab-5G" in text and "10.0.0.1" in text
    assert "7 pings" in text and ">=1 reply" in text


def test_what_it_tests_summarizes_serial_console_script(page):
    step = {
        "name": "FAT Memory", "category": "Console", "type": "serial",
        "channel": "ser1", "command": "", "expect_pass": [],
        "params": {"fct_console": True, "kind": "send",
                   "send": "cd /root/fct_assets && python3 fat.py --only-tests memory",
                   "expect_pass_re": "Overall result: PASS"},
    }
    page.load_fct_cases([{
        "name": "Memory", "kind": "op", "enable": True,
        "op_params": {"fct_step": step},
    }])
    text = page._fct_what_it_tests(0)
    assert "fat.py --only-tests memory" in text
    assert "Overall result: PASS" in text
