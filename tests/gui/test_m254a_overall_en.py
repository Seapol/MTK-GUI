# -*- coding: utf-8 -*-
"""M254a: the Overall Flow EN column is a silent, read-only indicator.

The permission refresh used to re-apply the EN flags WITHOUT the edit
guard, so every login wrote two "Overall Flow … enabled/disabled" lines
into the Event Log and the EN column looked identical on / off in the
disabled state.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild import flow_view  # noqa: E402
from mtkgui.gui.yamlbuild import steps_v2 as sv  # noqa: E402
from mtkgui.style import build_qss  # noqa: E402
from mtkgui.test_workflow_page import TestWorkFlowPage  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def logged(qapp, monkeypatch):
    """Every ``_log`` line of a freshly built page (construction included)."""
    lines: list[str] = []
    monkeypatch.setattr(TestWorkFlowPage, "_log",
                        lambda self, line: lines.append(line))
    page = TestWorkFlowPage()
    yield page, lines
    page.deleteLater()


def _overall_lines(lines):
    return [line for line in lines if line.startswith("Overall Flow")]


def test_fresh_page_logs_no_overall_flow_line(logged):
    _page, lines = logged
    assert _overall_lines(lines) == []


def test_apply_permissions_logs_no_overall_flow_line(logged):
    page, lines = logged
    for _ in range(2):
        page.apply_permissions({}, False)
        page.apply_permissions({"edit_ict": True}, True)
    assert _overall_lines(lines) == []


def test_en_indicator_is_high_contrast_and_still_read_only(logged):
    page, _lines = logged
    page.set_overall_en([True, False])
    table = page.overall
    on, off = table.item(0, 2), table.item(1, 2)
    assert on.text() == "✓"
    assert on.checkState() == Qt.CheckState.Checked
    assert on.font().bold() is True
    assert off.text() == ""
    assert off.checkState() == Qt.CheckState.Unchecked
    assert off.font().bold() is False
    for item in (on, off):
        assert not (item.flags() & Qt.ItemFlag.ItemIsEnabled)
        assert item.flags() & Qt.ItemFlag.ItemIsUserCheckable


def test_set_overall_en_is_not_logged(logged):
    page, lines = logged
    page.set_overall_en([True, True])
    assert _overall_lines(lines) == []


def test_lock_message_is_single_short_line():
    message = flow_view.lock_message("equipment")
    assert "\n" not in message
    assert len(message) < 80
    for key in ("parse_ict", "firmware"):
        assert sv.step_label(key) in message


def test_lock_banner_tones_have_qss_rules():
    qss = build_qss("Light")
    assert 'QLabel[tone="info"]' in qss
    assert 'QLabel[tone="warning"]' in qss
    assert 'QLabel[role="lockHint"]' in qss
