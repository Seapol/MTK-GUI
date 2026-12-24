# -*- coding: utf-8 -*-
"""Root test fixtures (P2-1, test-only — zero product-code change).

Creates ONE QApplication for the whole session before any test runs.
Engine demo code needs a QCoreApplication; when the GUI tests run in the
same process they need a full QApplication.  QApplication IS a
QCoreApplication subclass, so building it first satisfies both and
avoids the Qt abort from mixing the two app types in one process.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# M192: app_paths.work_dir() is evaluated at import time by the yamlbuild
# state store (STATE_DIR = app_paths.work_dir() / "state").  Test modules
# are imported during collection, BEFORE the session fixture below runs,
# so that constant used to point at the developer's <repo>/work and let
# one test's saved FCT model leak into a later test.  Pin the test work
# root before any test module is imported.
_WORK_ROOT = Path(tempfile.mkdtemp(prefix="mtkgui-tests-work-"))
os.environ["MTKGUI_WORK_DIR"] = str(_WORK_ROOT)

from PySide6.QtCore import QEvent, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _qapp_session():
    QApplication.instance() or QApplication([])
    yield


@pytest.fixture(autouse=True)
def _isolate_config_dir(tmp_path_factory, monkeypatch):
    """v2/C3: every test gets a FRESH writable config dir (seeded from the
    repo's factory files), so permissions / settings.json / report folder
    choices can never leak between tests or into the developer's config.

    The dir lives under the session's own temp base - never inside the
    test's ``tmp_path``, which some tests scan for unexpected artifacts.
    """
    from mtkgui import app_paths

    cfg = tmp_path_factory.mktemp("v2config") / "config"
    monkeypatch.setenv("MTKGUI_CONFIG_DIR", str(cfg))
    app_paths.ensure_config()
    return cfg


@pytest.fixture(autouse=True)
def _isolate_wifi_preferences():
    """M40/M41: the Wi-Fi tab reads/writes the QSettings ``wifi/*`` keys
    and the Console tab the ``console/*`` keys.  Every test starts from
    an empty set and the developer's real values are restored afterwards,
    so persisted data can never leak between tests (or into the
    developer's GUI)."""
    from PySide6.QtCore import QSettings

    from mtkgui.style import APP_NAME, APP_ORG
    settings = QSettings(APP_ORG, APP_NAME)
    keys = ["wifi/ap_ssid", "wifi/ap_ip", "wifi/host_ip",
            "wifi/ap_password",
            "console/port", "console/baudrate", "console/ssh_host",
            "console/ssh_user", "console/ssh_password",
            "console/scripts_local_dir", "console/pull_local_dir"]
    saved = {key: settings.value(key) for key in keys}
    for key in keys:
        settings.remove(key)
    settings.sync()
    yield
    for key in keys:
        settings.remove(key)
    for key, value in saved.items():
        if value is not None:
            settings.setValue(key, value)
    settings.sync()


@pytest.fixture(autouse=True)
def _drain_deferred_deletes():
    """Flush pending deleteLater()s and zero-timeout timers at every
    test boundary.

    Defense-in-depth against the PySide6 6.10.x SIGSEGV family (see
    mtkgui/qt_guard.py): a widget tree destroyed here can no longer be
    hit by a LATER test's event pump, and any still-pending zero-timeout
    timer fires NOW - every product callback is qt_safe-wrapped, so a
    timer outliving its context is a harmless no-op instead of a
    segfault inside activateTimers."""
    # Module-scoped fixtures create their MainWindow BEFORE this
    # function-scoped fixture starts.  Remember those top-level widgets
    # and never delete them between tests of the same module.
    app = QApplication.instance()
    keep = set(app.topLevelWidgets()) if app is not None else set()
    yield
    # Many GUI tests build a MainWindow without closing it.  Left alive,
    # hundreds of top-level widget trees pile up across the session and
    # the first global stylesheet change (theme tests) re-polishes all
    # of them for many minutes.  Hide and delete only the top-level
    # widgets created by THIS test (hide, not close: product closeEvent
    # may run real shutdown prompts that tests do not answer).
    if app is not None:
        for widget in list(app.topLevelWidgets()):
            if widget in keep:
                continue
            try:
                widget.hide()
                shutdown = getattr(widget, "shutdown_background_workers",
                                   None)
                if callable(shutdown):
                    shutdown()
            except Exception:            # noqa: BLE001 - test teardown
                pass
            try:
                widget.deleteLater()
            except RuntimeError:
                pass
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    QApplication.processEvents()


@pytest.fixture(scope="session", autouse=True)
def isolated_work_dir():
    """M96: every test runs against its own work folder, never against the
    developer's <repo>/work (which may hold saved report settings)."""
    os.environ["MTKGUI_WORK_DIR"] = str(_WORK_ROOT)
    return _WORK_ROOT


@pytest.fixture(autouse=True)
def _isolate_yamlbuild_state(tmp_path, monkeypatch):
    """M192: the yamlbuild model store is one JSON file per work dir.

    Redirect it into this test's tmp_path so a previous test's saved
    project (FCT list, module params) can never win over the fixture
    passed to the current test.  The store is imported here, after
    ``MTKGUI_WORK_DIR`` is pinned above, so its module-level path is
    already under the isolated root.
    """
    from mtkgui.gui.yamlbuild import store
    state = Path(tmp_path) / "state"
    monkeypatch.setattr(store, "STATE_DIR", state)
    monkeypatch.setattr(store, "STATE_FILE", state / "yamlbuild_state.json")


@pytest.fixture(autouse=True)
def _isolate_station_config(isolated_work_dir):
    """M186: a station file written by one test never leaks into the next."""
    from pathlib import Path
    station = Path(isolated_work_dir) / "Station_Equipment_config.yaml"
    station.unlink(missing_ok=True)
    yield
    station.unlink(missing_ok=True)


@pytest.fixture(scope="session", autouse=True)
def _station_template_guard():
    """M191: the station file now lives in ``config/``; delete the template
    a test created, but never a file that was already there."""
    from mtkgui import app_paths, station_config
    path = (app_paths.config_dir()
            / station_config.STATION_FILE_NAME)
    existed = path.exists()
    yield
    if not existed:
        path.unlink(missing_ok=True)
