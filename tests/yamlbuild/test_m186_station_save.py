# -*- coding: utf-8 -*-
"""M186 B: the Equipment page saves the station file (never the project
YAML), the save follows the ``equipment_config`` permission, a failed save
keeps the page dirty, and the control-board accept only marks dirty."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox  # noqa: E402

from mtkgui import app_paths  # noqa: E402
from mtkgui import station_config  # noqa: E402
from mtkgui.equipment_page import EquipmentPage  # noqa: E402
from mtkgui.permissions import ROLE_OPERATOR, ROLE_SUPERVISOR  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def page(qapp):
    p = EquipmentPage()
    yield p
    p.deleteLater()


@pytest.fixture()
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app_paths, "work_dir", lambda: tmp_path)
    monkeypatch.setattr(
        "mtkgui.yaml_build_page.save_project_state",
        lambda key, state: True)
    from mtkgui.main_window import MainWindow
    MainWindow.__test__ = False
    w = MainWindow(role=ROLE_SUPERVISOR, mode="Real", fixture="ATE")
    w._ensure_secondary_ui()
    yield w
    w._run_active = False
    w.close()
    w.deleteLater()


def _operator_window(qapp, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app_paths, "work_dir", lambda: tmp_path)
    monkeypatch.setattr(
        "mtkgui.yaml_build_page.save_project_state",
        lambda key, state: True)
    perm = {"equipment_config": True}
    monkeypatch.setattr("mtkgui.main_window.load_permissions",
                        lambda: dict(perm))
    from mtkgui.main_window import MainWindow
    MainWindow.__test__ = False
    return MainWindow(role=ROLE_OPERATOR, mode="Real", fixture="ATE")


def test_button_text_and_tooltip(page):
    assert page.btn_apply_save.text() == "Apply Save Station Config"
    assert page.btn_apply_save.toolTip() == (
        "Persist the station hardware into Station_Equipment_config.yaml")


def test_button_emits_station_save_requested(page):
    seen = []
    page.station_save_requested.connect(lambda: seen.append(True))
    page.btn_apply_save.click()
    assert seen == [True]


def test_save_writes_station_file_not_project_yaml(window, tmp_path,
                                                   monkeypatch):
    calls = []
    monkeypatch.setattr(window, "_save_yaml_to",
                        lambda *a, **k: calls.append("_save_yaml_to"))
    monkeypatch.setattr(window, "apply_and_save_yaml",
                        lambda *a, **k: calls.append("apply_and_save_yaml"))
    window.save_station_config()
    assert (tmp_path / station_config.STATION_FILE_NAME).is_file()
    assert calls == []
    assert window._project_path is None


def test_save_event_log_names_absolute_path(window, tmp_path, monkeypatch):
    logs = []
    monkeypatch.setattr(window, "_append_event_log",
                        lambda text, level="INFO": logs.append(text))
    window.save_station_config()
    path = str((tmp_path / station_config.STATION_FILE_NAME).resolve())
    assert f"Station config saved -> {path}" in logs


def test_operator_equipment_permission_can_save(qapp, tmp_path, monkeypatch):
    w = _operator_window(qapp, tmp_path, monkeypatch)
    try:
        w._ensure_secondary_ui()
        assert w._can_equipment_config is True
        assert w.equipment_page.btn_apply_save.isEnabled() is True
        w.save_station_config()
        assert (tmp_path / station_config.STATION_FILE_NAME).is_file()
    finally:
        w._run_active = False
        w.close()
        w.deleteLater()


def test_save_failure_keeps_dirty_and_writes_no_file(window, tmp_path,
                                                     monkeypatch):
    path = tmp_path / station_config.STATION_FILE_NAME
    if path.is_file():
        path.unlink()
    window.equipment_page.set_dirty(True)
    monkeypatch.setattr(
        station_config, "save_station",
        lambda *a, **k: (_ for _ in ()).throw(
            station_config.StationConfigError("boom")))
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: None)
    window.save_station_config()
    assert window.equipment_page._dirty is True
    assert not path.is_file()


def test_control_board_accept_marks_dirty_without_saving(page, monkeypatch):
    seen = []
    page.station_save_requested.connect(lambda: seen.append(True))
    monkeypatch.setattr(
        "mtkgui.equipment_page._ControlBoardDialog.exec",
        lambda self: QDialog.DialogCode.Accepted)
    page.open_entry("control_board")
    assert page._dirty is True
    assert seen == []
