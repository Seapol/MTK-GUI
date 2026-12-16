# -*- coding: utf-8 -*-
"""M254e (ISSUE-15): the Test Work Flow body is one vertical tab strip.

ICT / DAQ / FCT / Console replace the two stacked stage splitters, and
the run brings the matching tab forward without ever selecting DAQ or
Console on its own.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QTabWidget  # noqa: E402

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
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _emit_step(page, kind, row):
    page._runner._run_steps = [(kind, row)]
    page._on_debug_step_started(0)


def test_tab_strip_is_west_and_in_order(page):
    tabs = page.workflow_tabs
    assert isinstance(tabs, QTabWidget)
    assert tabs.tabPosition() == QTabWidget.TabPosition.West
    assert [tabs.tabText(i) for i in range(tabs.count())] == \
        ["ICT", "DAQ", "FCT", "Console"]
    assert tabs.count() == 4


def test_current_tab_starts_on_ict(page):
    assert page.workflow_tabs.currentWidget() is page._ict_tab
    assert page._ict_tab is page._ict_pane
    assert page._daq_tab is page.rails_group
    assert page._fct_tab is page._fct_pane
    assert page._console_tab is page.multi_console


def test_fct_step_brings_the_fct_tab_forward(page):
    _emit_step(page, "fct", 0)
    assert page.workflow_tabs.currentWidget() is page._fct_tab


def test_ict_step_brings_the_ict_tab_back(page):
    page.workflow_tabs.setCurrentWidget(page._fct_tab)
    _emit_step(page, "ict", 0)
    assert page.workflow_tabs.currentWidget() is page._ict_tab


def test_daq_and_console_are_never_auto_selected(page):
    for kind in ("ict", "fct", "ict", "fct"):
        _emit_step(page, kind, 0)
        assert page.workflow_tabs.currentWidget() not in (
            page._daq_tab, page._console_tab)
    # a manual click inside the same stage is not overridden
    page.workflow_tabs.setCurrentWidget(page._daq_tab)
    _emit_step(page, "fct", 0)          # same stage as before -> no switch
    assert page.workflow_tabs.currentWidget() is page._daq_tab


def test_stage_change_switches_again(page):
    _emit_step(page, "ict", 0)
    page.workflow_tabs.setCurrentWidget(page._console_tab)
    _emit_step(page, "fct", 0)          # stage changed -> follow it
    assert page.workflow_tabs.currentWidget() is page._fct_tab


def test_start_run_collapses_the_fct_details(page, qapp, tmp_path,
                                             monkeypatch):
    """A run start closes every open detail block and forgets the tab."""
    page._toggle_fct_details(0)
    page._toggle_fct_details(3)
    assert page._fct_expanded == {0, 3}
    rows_before = page.fct.rowCount()
    assert rows_before == len(page.fct_rows) + 2

    # reach the run body without instruments / files
    page.project_path = str(tmp_path / "plan.yaml")
    page.set_overall_en([True, True])
    page.serial_edit.setText("DUT-254")
    monkeypatch.setattr(page, "_station_requirement_errors", lambda: [])
    monkeypatch.setattr(page, "_plan_release_error", lambda: "")
    monkeypatch.setattr(page, "_console_port_preflight", lambda: True)
    monkeypatch.setattr(page, "_console_precondition_error", lambda: "")
    monkeypatch.setattr(page, "_ensure_rack_for_run", lambda: True)
    monkeypatch.setattr(page, "_pretest", lambda: True)
    from mtkgui.gui.yamlbuild import project_folder
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    monkeypatch.setattr(project_folder, "create_run_folder",
                        lambda run_id, root: (run_id, run_dir))
    started = []
    monkeypatch.setattr(page._runner, "start",
                        lambda *a, **k: started.append(True))
    page.workflow_tabs.setCurrentWidget(page._daq_tab)
    page.start_run()
    qapp.processEvents()
    assert started, "the run body was reached"
    assert page._fct_expanded == set()
    assert page.fct.rowCount() == len(page.fct_rows)
    assert page._auto_tab_kind is None
