# -*- coding: utf-8 -*-
"""M186 B: startup loads the station file (equipment + console ports +
fixture type), a missing file creates a template, an invalid file starts
read-only with Run disabled, and the station file lives outside the
package/config tree."""
from __future__ import annotations

import yaml

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui import app_paths  # noqa: E402
from mtkgui import station_config  # noqa: E402
from mtkgui.equipment_page import EquipmentPage  # noqa: E402
from mtkgui.permissions import ROLE_SUPERVISOR  # noqa: E402


def _write_station(tmp_path, data):
    path = tmp_path / station_config.STATION_FILE_NAME
    path.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
        encoding="utf-8")
    return path


def _valid_station(fixture="ATE"):
    equipment = {
        "daq973a": {
            "title": "DAQ973A Mainframe",
            "fields": {"Status": "Available"},
            "connection": {"interface": "GPIB",
                           "address": "GPIB0::9::INSTR"},
        },
    }
    return station_config.default_station(
        equipment,
        [{"name": "SER1", "kind": "serial",
          "params": {"port": "COM5"}}],
        fixture)


def _make_window(monkeypatch, tmp_path, fixture="ATE"):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app_paths, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(
        "mtkgui.yaml_build_page.save_project_state",
        lambda key, state: True)
    from mtkgui.main_window import MainWindow
    MainWindow.__test__ = False
    return MainWindow(role=ROLE_SUPERVISOR, mode="Real", fixture=fixture)


def test_help_button_opens_station_topic(qapp, monkeypatch):
    page = EquipmentPage()
    try:
        seen = []
        monkeypatch.setattr(
            "mtkgui.gui.help_content.open_topic",
            lambda key: seen.append(key) or True)
        page.btn_help.click()
        assert seen == ["station_equipment"]
    finally:
        page.deleteLater()


def test_missing_station_creates_template_and_logs(qapp, tmp_path,
                                                   monkeypatch):
    w = _make_window(monkeypatch, tmp_path)
    try:
        assert (tmp_path / station_config.STATION_FILE_NAME).is_file()
        text = w.event_log.toPlainText()
        assert "Station config not found - created at" in text
        assert str(tmp_path / station_config.STATION_FILE_NAME) in text
    finally:
        w._run_active = False
        w.close()
        w.deleteLater()


def test_startup_loads_equipment_configs(qapp, tmp_path, monkeypatch):
    _write_station(tmp_path, _valid_station())
    w = _make_window(monkeypatch, tmp_path)
    try:
        w._ensure_secondary_ui()
        cfg = w.equipment_page.configs["daq973a"]
        assert cfg["connection"]["address"] == "GPIB0::9::INSTR"
    finally:
        w._run_active = False
        w.close()
        w.deleteLater()


def test_startup_loads_console_ports(qapp, tmp_path, monkeypatch):
    _write_station(tmp_path, _valid_station())
    w = _make_window(monkeypatch, tmp_path)
    try:
        w._ensure_secondary_ui()
        mc = w.workflow_page.multi_console
        assert mc.channels["ser1"]["params"]["port"] == "COM5"
        # the legacy console list is migrated into the Equipment group,
        # so the first Config save cannot blank it
        groups = w.equipment_page.configs["host_pc"]["groups"]
        assert groups["serial"]["ser1"]["port"] == "COM5"
    finally:
        w._run_active = False
        w.close()
        w.deleteLater()


def test_station_fixture_type_wins_over_login(qapp, tmp_path, monkeypatch):
    _write_station(tmp_path, _valid_station(fixture="Manual"))
    w = _make_window(monkeypatch, tmp_path, fixture="ATE")
    try:
        assert w.fixture_type == "Manual"
    finally:
        w._run_active = False
        w.close()
        w.deleteLater()


def test_invalid_station_enters_readonly(qapp, tmp_path, monkeypatch):
    data = _valid_station()
    data["schema_version"] = 2
    _write_station(tmp_path, data)
    w = _make_window(monkeypatch, tmp_path)
    try:
        assert w._station_config is None
        assert w._station_readonly is True
        text = w.event_log.toPlainText()
        assert "Station config invalid:" in text
        assert "Equipment is read-only and Run is disabled" in text
    finally:
        w._run_active = False
        w.close()
        w.deleteLater()


def test_readonly_disables_equipment_config_and_run(qapp, tmp_path,
                                                   monkeypatch):
    data = _valid_station()
    data["schema_version"] = 2
    _write_station(tmp_path, data)
    w = _make_window(monkeypatch, tmp_path)
    try:
        w._ensure_secondary_ui()
        assert w.equipment_page.btn_apply_save.isEnabled() is False
        assert w.equipment_page.btn_identify.isEnabled() is False
        assert w.workflow_page.btn_run.isEnabled() is False
    finally:
        w._run_active = False
        w.close()
        w.deleteLater()


def test_station_file_is_under_config_dir():
    path = station_config.station_path()
    assert path == app_paths.config_dir() / station_config.STATION_FILE_NAME
    assert "mtkgui" not in path.parts


def test_template_save_failure_does_not_crash_startup(qapp, tmp_path,
                                                     monkeypatch):
    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr("mtkgui.station_config.save_station", boom)
    w = _make_window(monkeypatch, tmp_path)
    try:
        assert w is not None
        assert w._station_config is None
        assert w._station_readonly is True
        assert "Station config could not be created:" in \
            w.event_log.toPlainText()
    finally:
        w._run_active = False
        w.close()
        w.deleteLater()


def test_equipment_console_edit_syncs_the_console_tabs(qapp, tmp_path,
                                                       monkeypatch):
    _write_station(tmp_path, _valid_station())
    w = _make_window(monkeypatch, tmp_path)
    try:
        w._ensure_secondary_ui()
        groups = w.equipment_page.configs["host_pc"]["groups"]
        groups["serial"]["ser2"]["port"] = "COM9"
        groups["serial"]["ser2"]["baud"] = "921600"
        w._sync_console_channels()
        params = w.workflow_page.multi_console.channels["ser2"]["params"]
        assert params["port"] == "COM9"
        assert params["baudrate"] == 921600
        # blanking the Equipment field must clear the tab value, not
        # keep it through the old merge path
        groups["serial"]["ser2"]["port"] = ""
        w._sync_console_channels()
        assert w.workflow_page.multi_console.channels["ser2"]["params"][
            "port"] == ""
        assert w.workflow_page.multi_console.channels["ser2"]["row"].\
            combo_port.currentText() == ""
    finally:
        w._run_active = False
        w.close()
        w.deleteLater()


def test_console_config_request_builds_equipment_on_demand(
        qapp, tmp_path, monkeypatch):
    """F4: the Console Config request routes to Equipment serial/SSH."""
    w = _make_window(monkeypatch, tmp_path)
    try:
        seen = []
        monkeypatch.setattr(
            EquipmentPage, "open_console_config",
            lambda self, group: seen.append(group))
        w.workflow_page.multi_console.config_requested.emit("ser2")
        assert w._secondary_built is True
        assert seen == ["serial"]
    finally:
        w._run_active = False
        w.close()
        w.deleteLater()
