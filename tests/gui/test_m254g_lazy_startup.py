# -*- coding: utf-8 -*-
"""M254g (ISSUE-14): lazy startup - the window appears, then the rest.

``MainWindow.__init__`` must not run the non-first-paint work
synchronously, and ``main.py`` retires the startup progress only after
the main window has painted.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.main_window import MainWindow  # noqa: E402

MainWindow.__test__ = False


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_deferred_startup_waits_for_the_first_event_loop_turn(qapp):
    window = MainWindow(role="Supervisor", mode="Virtual", fixture="ATE")
    try:
        # construction is over, the deferred batch has NOT run yet
        assert window._deferred_startup_done is False
        qapp.processEvents()
        assert window._deferred_startup_done is True
        # the deferred batch is idempotent
        window._run_deferred_startup()
        assert window._deferred_startup_done is True
    finally:
        window.close()
        window.deleteLater()
        qapp.processEvents()


def test_secondary_pages_stay_lazy_until_asked(qapp):
    """Equipment / Yaml Build keep their M14 deferral (they are not part
    of the first paint either)."""
    window = MainWindow(role="Supervisor", mode="Virtual", fixture="ATE")
    try:
        assert window._secondary_built is False
        qapp.processEvents()
        window.close()
    finally:
        window.deleteLater()
        qapp.processEvents()


def test_main_retires_the_progress_after_the_first_paint():
    """Static check: main.py shows the window and pumps events BEFORE it
    closes the startup progress."""
    source = Path(__file__).resolve().parents[2] / "main.py"
    text = source.read_text(encoding="utf-8")
    show = text.index("window.show()")
    pump = text.index("app.processEvents()", show)
    close = text.index("progress.close()", show)
    assert show < pump < close
