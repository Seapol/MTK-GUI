# -*- coding: utf-8 -*-
"""apply_gui_theme dedup guard: re-applying the SAME theme must NOT
call QApplication.setStyleSheet again - Qt re-polishes every widget of
every live window on each call, which made MainWindow construction
pathologically slow once several windows were alive (the observed
"status bar / login fixture tests hang at 100 % CPU")."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.main_window import MainWindow  # noqa: E402
from mtkgui.style import GUI_THEMES  # noqa: E402

ROLE_SUPERVISOR = "Supervisor"
FIXTURE_ATE = "ATE"


@pytest.fixture()
def window(qapp):
    # do NOT reset MainWindow._applied_theme here: forcing a real
    # setStyleSheet in a long session re-polishes every widget of
    # every live window and can crash Qt (that is exactly what the
    # dedup guard exists to avoid)
    w = MainWindow(role=ROLE_SUPERVISOR, fixture=FIXTURE_ATE)
    yield w
    w.close()
    w.deleteLater()


@pytest.fixture(autouse=True)
def _isolated_theme_settings(tmp_path, monkeypatch):
    """Keep apply_gui_theme's persisted choice out of the repo config.

    The production setting is user-owned; a test that switches themes
    must not rewrite ``config/settings.json`` for the next test (the
    settings round-trip test expects the factory Light default)."""
    monkeypatch.setenv("MTKGUI_CONFIG_DIR", str(tmp_path / "config"))


def test_same_theme_skips_stylesheet_reset(window, monkeypatch):
    calls = []
    monkeypatch.setattr(QApplication, "setStyleSheet",
                        lambda _app, qss: calls.append(qss))
    # the same theme again: NO re-polish ...
    window.apply_gui_theme(window._applied_theme or
                           next(iter(GUI_THEMES)))
    assert calls == []
    # ... but switching to another theme DOES restyle the app
    other = next(n for n in GUI_THEMES
                 if n != MainWindow._applied_theme)
    window.apply_gui_theme(other)
    assert len(calls) == 1
    assert MainWindow._applied_theme == other


def test_unknown_theme_is_ignored(window, monkeypatch):
    calls = []
    monkeypatch.setattr(QApplication, "setStyleSheet",
                        lambda _app, qss: calls.append(qss))
    window.apply_gui_theme("not-a-theme")
    assert calls == []
