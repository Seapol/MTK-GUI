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

from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QDialog,
    QMessageBox,
    QTabWidget,
)

from mtkgui.test_workflow_page import (  # noqa: E402
    WORKFLOW_BUTTON_HEIGHT,
    WORKFLOW_BUTTON_WIDTH,
    WORKFLOW_TAB_LENGTH,
    WORKFLOW_TAB_WIDTH,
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
    assert page.btn_daq.text() == "Open DAQ Power Rails"
    assert page.btn_console.text() == "Open Console"
    assert page.btn_daq.size().width() == WORKFLOW_BUTTON_WIDTH
    assert page.btn_console.size().width() == WORKFLOW_BUTTON_WIDTH
    assert page.btn_daq.size().height() == WORKFLOW_BUTTON_HEIGHT
    assert page.btn_console.size().height() == WORKFLOW_BUTTON_HEIGHT
    assert page._daq_dialog is None
    assert page._console_dialog is None


def test_stage_tabs_are_fixed_and_long(page, qapp):
    bar = page.workflow_tab_bar
    assert bar is page.workflow_tabs.tabBar()
    assert bar.width() == WORKFLOW_TAB_WIDTH
    for i in range(page.workflow_tabs.count()):
        assert bar.tabRect(i).width() == WORKFLOW_TAB_WIDTH
        assert bar.tabRect(i).height() == WORKFLOW_TAB_LENGTH


def test_stage_buttons_are_left_aligned(page):
    from PySide6.QtCore import Qt
    for pane, button in ((page._ict_tab, page.btn_daq),
                         (page._fct_tab, page.btn_console)):
        row = pane.layout().itemAt(0).layout()
        assert row.itemAt(0).widget() is button
        assert row.itemAt(0).alignment() & Qt.AlignmentFlag.AlignLeft
        # Do not call spacerItem() here: PySide6 6.10.x can leak the
        # temporary QSpacerItem wrapper and later hand it back for an
        # unrelated freed QWidget address.  A non-widget item proves the
        # trailing expander is present without creating that wrapper.
        tail = row.itemAt(row.count() - 1)
        assert tail is not None and tail.widget() is None


def test_running_tab_animates_and_clears_on_finish(page, qapp):
    bar = page.workflow_tab_bar
    assert bar.running_index() == -1
    assert not bar._timer.isActive()
    _emit_step(page, "fct", 0)
    assert bar.running_index() == 1
    assert bar._timer.isActive()
    before = bar._phase
    bar._advance_sweep()
    assert bar._phase != before
    _emit_step(page, "ict", 0)
    assert bar.running_index() == 0
    page._on_run_finished({
        "reason": "complete", "progress": 0, "total": 0,
        "reset_phase": True, "remaining": [], "counted": False,
        "cycle_s": 0.0,
    })
    assert bar.running_index() == -1
    assert not bar._timer.isActive()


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


def test_console_jump_opens_fct_popup_and_focuses_channel(page, qapp):
    page.workflow_tabs.setCurrentWidget(page._ict_tab)
    mc = page.multi_console
    dlg = page.open_console_channel("ser1")
    qapp.processEvents()
    assert page.workflow_tabs.currentWidget() is page._fct_tab
    assert page._console_dialog is dlg
    assert dlg.isVisible()
    assert mc.parentWidget() is dlg
    assert mc._tabs.currentWidget() is mc.channels["ser1"]["tab_page"]


def test_console_port_preflight_go_opens_console_popup(
        page, qapp, monkeypatch):
    page.fct_op_params = [{"fct_step": {"channel": "ser1"}}]
    mc = page.multi_console
    mc.channels["ser1"]["runtime_port"] = ""
    seen: dict = {}

    def fake_exec(box):
        seen["box"] = box
        return 0

    def fake_clicked(box):
        return next(b for b in box.buttons()
                    if b.text() == "Go to Console")

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(QMessageBox, "clickedButton", fake_clicked)
    assert page._console_port_preflight() is False
    qapp.processEvents()
    assert "box" in seen
    assert page.workflow_tabs.currentWidget() is page._fct_tab
    dlg = page._console_dialog
    assert isinstance(dlg, QDialog)
    assert dlg.isVisible()
    assert mc.parentWidget() is dlg
    assert mc._tabs.currentWidget() is mc.channels["ser1"]["tab_page"]