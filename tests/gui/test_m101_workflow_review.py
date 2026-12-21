# -*- coding: utf-8 -*-
"""M101: Test Work Flow page review (2x2 body, float/dock tables, Console
tabs + Command Helper, status-bar progress width)."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.test_workflow_page import TestWorkFlowPage  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def page(qapp):
    p = TestWorkFlowPage()
    yield p
    p.deleteLater()


def test_fct_default_rows_drop_flash_gui_suffix(page):
    names = list(page.fct_rows)
    assert "MessageGoStop: Flash FAT Firmware" in names
    assert "MessageGoStop: Flash OOBE Firmware" in names
    assert not any("(3rd-party GUI)" in n for n in names)


def test_body_is_two_vertical_tabs(page, qapp):
    """M267: only the two judged stages stay in the West tab strip;
    DAQ and Console open from buttons inside ICT and FCT."""
    from PySide6.QtWidgets import QTabWidget
    page.resize(1200, 900)
    page.show()
    qapp.processEvents()
    tabs = page.workflow_tabs
    assert isinstance(tabs, QTabWidget)
    assert tabs.tabPosition() == QTabWidget.TabPosition.West
    assert [tabs.tabText(i) for i in range(tabs.count())] == \
        ["ICT", "FCT"]
    assert tabs.currentWidget() is page._ict_tab
    assert tabs.widget(0) is page._ict_tab
    assert tabs.widget(1) is page._fct_tab
    assert page.btn_daq.text() == "Open DAQ Power Rails"
    assert page.btn_console.text() == "Open Console"


def test_chevron_collapse_widgets_are_gone(page):
    """M254e removed the per-stage collapse chevrons with the splitters."""
    for name in ("_ict_splitter", "_fct_splitter", "_vertical_splitter",
                 "_ict_chevron", "_fct_chevron", "_ict_right", "_fct_right",
                 "_mid_splitter"):
        assert not hasattr(page, name), name


def test_no_collapse_state_is_persisted(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    store = QSettings(str(tmp_path / "settings.ini"),
                      QSettings.Format.IniFormat)
    monkeypatch.setattr("mtkgui.test_workflow_page.QSettings",
                        lambda *a, **k: store)
    first = TestWorkFlowPage()
    first.resize(1200, 900)
    first.show()
    qapp.processEvents()
    first.workflow_tabs.setCurrentWidget(first._fct_tab)
    qapp.processEvents()
    # M254e: nothing about the old pane collapse survives
    assert store.value("workflow_page/ict_collapsed") is None
    assert store.value("workflow_page/fct_collapsed") is None
    assert store.value("workflow_page/vertical") is None
    second = TestWorkFlowPage()
    second.show()
    qapp.processEvents()
    assert second.workflow_tabs.currentWidget() is second._ict_tab
    first.deleteLater()
    second.deleteLater()


def test_double_click_ict_floats_readonly_and_docks_back(page, qapp):
    page.resize(1200, 900)
    page.show()
    qapp.processEvents()
    page.ict.cellDoubleClicked.emit(0, 0)
    qapp.processEvents()
    assert page._ict_float_win is not None
    assert page.ict.parent() is page._ict_float_win
    assert page._ict_placeholder is not None
    assert page._ict_float_win.isVisible()
    page._dock_table("ict")
    qapp.processEvents()
    assert page._ict_float_win is None
    assert page.ict.parent() is page._ict_pane
    assert page._ict_placeholder is None


def test_double_click_fct_floats_readonly_and_docks_back(page, qapp):
    page.resize(1200, 900)
    page.show()
    qapp.processEvents()
    page.fct.cellDoubleClicked.emit(0, 0)
    qapp.processEvents()
    assert page._fct_float_win is not None
    assert page.fct.parent() is page._fct_float_win
    assert page._fct_placeholder is not None
    page._dock_table("fct")
    qapp.processEvents()
    assert page._fct_float_win is None
    assert page.fct.parent() is page._fct_pane
    assert page._fct_placeholder is None


def test_context_menu_has_edit_sequence_gated(page):
    import inspect
    src = inspect.getsource(page._ict_context_menu)
    assert "Edit sequence..." in src
    assert "_can_edit_ict" in src
    src = inspect.getsource(page._fct_context_menu)
    assert "Edit sequence..." in src
    assert "_can_edit_fct" in src


def test_edit_sequence_emits_build_requested(page):
    emitted_ict = []
    emitted_fct = []
    page.ict_build_requested.connect(lambda: emitted_ict.append(True))
    page.fct_build_requested.connect(lambda: emitted_fct.append(True))
    page._emit_edit_sequence("ict")
    page._emit_edit_sequence("fct")
    assert emitted_ict == [True]
    assert emitted_fct == [True]


def test_console_uses_tabs_one_per_channel(page):
    from PySide6.QtWidgets import QTabWidget
    mc = page.multi_console
    assert isinstance(mc._tabs, QTabWidget)
    assert mc._tabs.count() == len(mc.channels)
    labels = [mc._tabs.tabText(i) for i in range(mc._tabs.count())]
    assert labels == ["SER1", "SER2", "SER3", "SER4", "SSH1"]
    for key, channel in mc.channels.items():
        assert channel["label"] in labels


def test_add_remove_controls_absent(page):
    mc = page.multi_console
    assert getattr(mc, "btn_add_serial", None) is None
    assert getattr(mc, "btn_add_ssh", None) is None
    assert getattr(mc, "btn_remove", None) is None


def test_console_float_and_dock_back(page, qapp):
    mc = page.multi_console
    key = "ser1"
    console_window = mc.channels[key]["console_window"]
    tab_page = mc.channels[key]["tab_page"]
    assert console_window.parent() is tab_page
    assert mc._float_win[key] is None
    mc._float_console(key)
    qapp.processEvents()
    assert mc._float_win[key] is not None
    assert console_window.parent() is mc._float_win[key]
    assert mc.channels[key]["placeholder"] is not None
    mc._dock_console(key)
    qapp.processEvents()
    assert mc._float_win[key] is None
    assert console_window.parent() is tab_page
    assert mc.channels[key]["placeholder"] is None


def test_command_helper_shows_linux_only_and_fills_send(page):
    from mtkgui.command_library import load_command_library
    mc = page.multi_console
    console_window = mc.channels["ser1"]["console_window"]
    helper = console_window._cmd_helper
    send_panel = console_window.send_panel

    assert "Cmd Helper: Linux" in helper.btn_toggle.text()
    assert all(e["category"] == "linux" for e in helper.entries)
    assert helper._chips
    assert all(b.text() for b in helper._chips)
    assert all(b.text() != "Insert" for b in helper._insert_btns)

    library = load_command_library()
    non_linux = [e for e in library if e["category"] != "linux"]
    assert non_linux  # sanity: the shared library carries other categories
    shown = {e["name"] for e in helper.entries}
    assert not any(e["name"] in shown for e in non_linux)

    sent = []
    console_window.send_requested.connect(lambda *a: sent.append(a))
    helper.fill_send("uname -a")
    assert send_panel.edit.text() == "uname -a"
    assert sent == []


def test_status_progress_bounded_width(qapp):
    """M101-E pinned a fixed 350 px bar; M163-D3 measured that a fixed bar
    overlaps the permanent widgets at <= 1280 px, so the contract is now a
    bounded, stretchable one (350 px look, 160 px floor)."""
    from mtkgui.main_window import MainWindow
    w = MainWindow(role="Supervisor")
    try:
        assert w.status_progress.minimumWidth() == 160
        assert w.status_progress.maximumWidth() == 350
    finally:
        w.close()
        w.deleteLater()





def test_console_page_help_and_per_tab_actions(page):
    mc = page.multi_console
    assert mc.btn_help.text() == "Help"
    key = "ser1"
    channel = mc.channels[key]
    for button in ("btn_open", "btn_close", "btn_config"):
        assert channel[button].isVisibleTo(mc)
    assert channel["btn_open"].isEnabled()
    assert not channel["btn_close"].isEnabled()

    mc.on_connection_changed(key, True)
    assert not channel["btn_open"].isEnabled()
    assert channel["btn_close"].isEnabled()
    mc.on_connection_changed(key, False)
    assert channel["btn_open"].isEnabled()

    requested = []
    mc.config_requested.connect(requested.append)
    channel["btn_config"].click()
    assert requested == [key]


def test_command_helper_has_diagnostics_and_control_groups(page):
    helper = page.multi_console.channels["ser1"]["console_window"]._cmd_helper
    groups = {e.get("group") for e in helper.entries}
    assert {"Diagnostics", "Control"} <= groups
    control = {e["name"] for e in helper.entries
               if e.get("group") == "Control"}
    assert control
    helper.combo_group.setCurrentText("Control")
    assert {b.text() for b in helper._chips} == control

    helper._toggle()
    assert helper._collapsed
    assert not helper.scroll.isVisibleTo(helper)
    assert helper.combo_group.isVisibleTo(helper)
    assert helper.edit_search.isVisibleTo(helper)
    helper._toggle()
    assert not helper._collapsed
    assert helper.scroll.isVisibleTo(helper)


class _StubRunner:
    def __init__(self, verdict, results):
        self._verdict = verdict
        self._results = results

    def verdict(self):
        return self._verdict


def test_only_done_steps_report_ignore(qapp):
    """M201: a run that only completed structure steps is IGNORE."""
    from PySide6.QtWidgets import QLabel
    stub = type("Page", (), {})()
    stub.run_state = "idle"
    stub._interrupted = False
    stub.virtual_mode = False
    stub._runner = _StubRunner(None, {("fct", 0): "Done",
                                      ("fct", 1): "Done"})
    stub._judge_verdict = lambda: None
    stub.result_label = QLabel()
    stub._refresh_stats = lambda: None
    TestWorkFlowPage._update_result(stub)
    assert stub.result_label.text() == "IGNORE"
