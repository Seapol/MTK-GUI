# -*- coding: utf-8 -*-
"""M254e / M267: the Test Work Flow body is one vertical tab strip.

ICT / FCT are the only stage tabs.  DAQ belongs to ICT and Console
belongs to FCT; each opens as a non-modal popup from a button inside its
stage, using the same live pane instance.  The run brings the matching
stage tab forward and never opens either popup on its own.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QDialog, QTabWidget  # noqa: E402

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
    for attr in ("_daq_dialog", "_console_dialog"):
        dlg = getattr(w, attr, None)
        if dlg is not None:
            dlg.close()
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
        ["ICT", "FCT"]
    assert tabs.count() == 2


def test_current_tab_starts_on_ict(page):
    assert page.workflow_tabs.currentWidget() is page._ict_tab
    assert page._ict_tab is page._ict_pane
    assert page._daq_tab is page.rails_group
    assert page._fct_tab is page._fct_pane
    assert page._console_tab is page.multi_console
    assert page.btn_daq.text() == "DAQ"
    assert page.btn_console.text() == "Console"
    assert page._daq_dialog is None
    assert page._console_dialog is None


def test_fct_step_brings_the_fct_tab_forward(page):
    _emit_step(page, "fct", 0)
    assert page.workflow_tabs.currentWidget() is page._fct_tab


def test_ict_step_brings_the_ict_tab_back(page):
    page.workflow_tabs.setCurrentWidget(page._fct_tab)
    _emit_step(page, "ict", 0)
    assert page.workflow_tabs.currentWidget() is page._ict_tab


def test_daq_button_opens_a_reusable_non_modal_popup(page, qapp):
    page.btn_daq.click()
    qapp.processEvents()
    dlg = page._daq_dialog
    assert isinstance(dlg, QDialog)
    assert dlg.isVisible()
    assert dlg.isModal() is False
    assert page._daq_tab.parentWidget() is dlg
    assert page._daq_tab.isVisible()
    first = dlg
    dlg.close()
    page.btn_daq.click()
    qapp.processEvents()
    assert page._daq_dialog is first
    assert dlg.isVisible()


def test_console_button_opens_a_reusable_non_modal_popup(page, qapp):
    page.btn_console.click()
    qapp.processEvents()
    dlg = page._console_dialog
    assert isinstance(dlg, QDialog)
    assert dlg.isVisible()
    assert dlg.isModal() is False
    assert page._console_tab.parentWidget() is dlg
    assert page.multi_console.parentWidget() is dlg
    first = dlg
    dlg.close()
    page.btn_console.click()
    qapp.processEvents()
    assert page._console_dialog is first
    assert dlg.isVisible()


def test_runs_never_open_support_popups_and_keep_the_stage_tab(page):
    for kind in ("ict", "fct", "ict", "fct"):
        _emit_step(page, kind, 0)
        assert page.workflow_tabs.currentWidget() in (
            page._ict_tab, page._fct_tab)
    assert page._daq_dialog is None
    assert page._console_dialog is None


def test_manual_popup_stays_open_across_a_stage_change(page, qapp):
    page.btn_daq.click()
    qapp.processEvents()
    _emit_step(page, "fct", 0)
    assert page.workflow_tabs.currentWidget() is page._fct_tab
    assert page._daq_dialog is not None and page._daq_dialog.isVisible()


def test_stage_change_switches_again(page):
    page._auto_tab_kind = "ict"
    page.workflow_tabs.setCurrentWidget(page._ict_tab)
    page._auto_switch_tab("fct")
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
    page.btn_console.click()
    qapp.processEvents()
    page.start_run()
    qapp.processEvents()
    assert started, "the run body was reached"
    assert page._fct_expanded == set()
    assert page.fct.rowCount() == len(page.fct_rows)
    assert page._auto_tab_kind is None