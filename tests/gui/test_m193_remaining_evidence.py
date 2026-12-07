# -*- coding: utf-8 -*-
"""M193 remaining evidence for the 2026-12-06 audit.

Four audit points had code on disk but no dedicated automated check:

* ID 22 - block diagram opens at 75 % and Fit switches to auto-fit
* ID 29 - Performance Timing Log writes a Markdown report
* ID 30 - a page switch records its real duration
* ID 31 - the stack sampler formats [STACK] evidence for a frozen GUI

These tests do not exercise hardware; they prove the GUI paths the audit
called "code landed".
"""
from __future__ import annotations

import sys
import threading

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QFileDialog  # noqa: E402

from mtkgui import startup_timing as st  # noqa: E402
from mtkgui.equipment_page import EquipmentPage  # noqa: E402
from mtkgui.gui.perf_log_view import PerfLogDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


# ------------------------------------------------------------------ ID 22
def test_equipment_diagram_opens_at_75_percent_and_fit_autofits(qapp):
    page = EquipmentPage()
    page.resize(1600, 950)
    page.show()
    qapp.processEvents()
    try:
        assert page.view.transform().m11() == pytest.approx(0.75)
        assert page.view._auto_fit is False
        page.view.zoom_fit()
        qapp.processEvents()
        assert page.view._auto_fit is True
        page.view.zoom_in()
        assert page.view._auto_fit is False
    finally:
        page.close()
        page.deleteLater()


# ------------------------------------------------------------------ ID 29
def test_perf_log_exports_markdown(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(st, "_ENABLED", True)
    st.mark("m193 export marker", category="ui")
    target = tmp_path / "m193_timing.md"

    def choose(*_args, **_kwargs):
        return str(target), "Markdown (*.md)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(choose))
    dlg = PerfLogDialog()
    try:
        dlg._export_markdown()
        text = target.read_text(encoding="utf-8")
        assert "# MTK GUI Performance Timing Report" in text
        assert "m193 export marker" in text
        assert "```text" in text
    finally:
        dlg.close()
        dlg.deleteLater()


# ------------------------------------------------------------------ ID 30
def test_page_switch_records_its_duration(qapp, tmp_path, monkeypatch):
    from mtkgui import app_paths
    from mtkgui.main_window import MainWindow

    monkeypatch.setattr(app_paths, "config_dir", lambda: tmp_path)
    marks: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "mtkgui.main_window._startup_mark",
        lambda label, category=None, **_kw: marks.append(
            (label, category or "")))
    window = MainWindow(role="Supervisor", mode="Real", fixture="ATE")
    try:
        marks.clear()
        window._on_page_switched(0)
        qapp.processEvents()
        assert any(label.startswith("page switch ->") and "s)" in label
                   for label, _cat in marks), marks
    finally:
        window._run_active = False
        window.close()
        window.deleteLater()


# ------------------------------------------------------------------ ID 31
def test_stack_sampler_formats_gui_thread_evidence():
    text = st._stack_sample_text(
        threading.main_thread().ident, 0.512)
    assert text is not None
    assert text.startswith("[STACK] GUI thread during freeze (0.512s")
    assert "test_m193_remaining_evidence" in text
    assert "line" in text
