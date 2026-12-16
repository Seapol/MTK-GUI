# -*- coding: utf-8 -*-
"""M254g (ISSUE-14): Close Yaml / Load Yaml stalls.

Close Yaml runs through the delayed progress (never flashes for a fast
close), and the factory reset rebuilds every model / panel ONCE instead
of running the same refresh twice.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.main_window import MainWindow  # noqa: E402

MainWindow.__test__ = False


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def window(qapp):
    w = MainWindow(role="Supervisor", mode="Virtual", fixture="ATE")
    yield w
    w.close()
    w.deleteLater()
    qapp.processEvents()


def test_close_yaml_uses_the_delayed_progress(window, monkeypatch):
    """Close Yaml routes the reset through busy_progress (delay 0.3)."""
    from mtkgui.gui import progress_dialog

    seen: list[dict] = []

    class _Recorder:
        def __init__(self, *args, **kwargs):
            seen.append({"args": args, "kwargs": kwargs})

        def __enter__(self):
            return self._stage

        def __exit__(self, *_exc):
            return False

        @staticmethod
        def _stage(value, label):
            seen.append({"stage": (value, label)})

    monkeypatch.setattr(progress_dialog, "busy_progress", _Recorder)
    window.close_yaml()
    assert seen, "Close Yaml must wrap the reset in the delayed progress"
    assert seen[0]["args"][1] == "Closing project…"
    assert seen[0]["kwargs"]["delay"] == 0.3
    # the stage callback reports progress while the reset runs
    assert any("stage" in entry for entry in seen)


def test_factory_reset_refreshes_the_wizard_once(window, monkeypatch):
    """No duplicated panel rebuild: one refresh_from_model per reset."""
    page = window.yaml_build_page          # builds the Yaml Build page
    wizard = window._yaml_wizard
    assert wizard is not None
    calls: list[int] = []
    monkeypatch.setattr(wizard, "refresh_from_model",
                        lambda: calls.append(1))
    window._reset_to_factory()
    assert len(calls) == 1


def test_reset_does_not_build_the_yaml_page_for_an_unopened_tab(
        qapp, monkeypatch):
    """A reset before the Yaml Build tab was ever opened must not build
    it just to clear its (empty) state."""
    w = MainWindow(role="Supervisor", mode="Virtual", fixture="ATE")
    try:
        assert getattr(w, "_yaml_build_page", None) is None
        w._reset_to_factory()
        assert getattr(w, "_yaml_build_page", None) is None
    finally:
        w.close()
        w.deleteLater()
        qapp.processEvents()


def test_yaml_load_starts_on_the_next_event_loop_turn(window, tmp_path,
                                                      qapp, monkeypatch):
    """The stage chain is started by QTimer.singleShot(0, …) so the
    progress dialog paints before the first (blocking) stage."""
    import yaml as _yaml
    path = tmp_path / "plan.yaml"
    path.write_text(_yaml.safe_dump({
        "product": {"part_number": "P1", "core_id": "1"},
        "test_workflow": {"ict_test_cases": [], "fct_test_cases": []},
    }), encoding="utf-8")
    ran: list[str] = []
    original = MainWindow._yaml_load_next
    monkeypatch.setattr(MainWindow, "_yaml_load_next",
                        lambda self: (ran.append("stage"), original(self)))
    window._begin_yaml_load(str(path))
    # nothing ran synchronously - the dialog/status must paint first
    assert ran == []
    while getattr(window, "_yaml_loading", False):
        qapp.processEvents()
    assert ran and window.workflow_page.part_edit.text() == "P1"
