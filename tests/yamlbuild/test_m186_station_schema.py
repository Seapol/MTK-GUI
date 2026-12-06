# -*- coding: utf-8 -*-
"""M186 A: the station config schema, path and loader."""
from __future__ import annotations

import pytest

from mtkgui import app_paths
from mtkgui import station_config as sc

EQUIPMENT = {
    "host_pc": {"title": "Host PC", "groups": {
        "serial": {"ser1": {"port": "COM4"}},
        "ssh": {"ssh1": {"host": "192.168.1.8"}},
        "rj45": {"host_ip": "10.0.0.2"},
        "wifi": {"host_ip": "10.0.1.2"},
        "bluetooth": {"adapter": "hci0"},
    }},
    "router": {"title": "Router", "groups": {
        "enabled": {"enabled": True},
    }},
    "daq973a": {"title": "DAQ973A"},
    "u2355a": {"title": "U2355A"},
    "psu": {"title": "N5747A"},
    "m908a_1": {"title": "M908A 1"},
    "m908a_2": {"title": "M908A 2"},
    "m907a": {"title": "M907A"},
    "fixture": {"title": "Fixture"},
    "control_board": {"title": "Control Board",
                      "groups": {"signals": {"press": {}}}},
}

CONSOLE = [
    {"name": "SER1", "kind": "serial", "params": {"port": "COM4"}},
    {"name": "SSH1", "kind": "ssh", "params": {"host": "192.168.1.8"}},
]


def _station(**overrides):
    data = sc.default_station(EQUIPMENT, CONSOLE, "ATE")
    data.update(overrides)
    return data


def _write(tmp_path, data):
    import yaml
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / sc.STATION_FILE_NAME).write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
        encoding="utf-8")


def test_station_path_uses_config_dir():
    assert sc.station_path() == app_paths.config_dir() / sc.STATION_FILE_NAME


def test_default_station_has_required_blocks():
    data = sc.default_station(EQUIPMENT, CONSOLE, "ATE")
    assert data["schema_version"] == 1
    assert data["station"]["id"].startswith("STN-")
    assert data["station"]["host"]
    assert data["equipment"] is not EQUIPMENT
    assert data["equipment"]["daq973a"]["setup_state"] == "absent"
    assert "setup_state" not in EQUIPMENT["daq973a"]
    assert data["equipment"]["host_pc"]["title"] == EQUIPMENT["host_pc"]["title"]
    assert data["console"] == CONSOLE
    assert set(data["capabilities"]) == {
        "instruments", "resources", "fixture", "console", "peripherals",
        "functions"}


def test_station_roundtrip_preserves_unknown_keys(tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "config_dir", lambda: tmp_path)
    data = _station(_extra_top="keep", station={"id": "STN-X", "host": "H",
                                                "saved_at": "", "revision": 0,
                                                "custom": "keep"})
    data["equipment"]["host_pc"]["groups"]["rj45"]["custom"] = "keep"
    path = sc.save_station(data)
    loaded = sc.load_station(path)
    assert loaded["_extra_top"] == "keep"
    assert loaded["station"]["custom"] == "keep"
    assert loaded["equipment"]["host_pc"]["groups"]["rj45"]["custom"] == "keep"


def test_save_increments_revision_and_stamps_time(tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "config_dir", lambda: tmp_path)
    path = sc.station_path()
    sc.save_station(_station())
    first = sc.load_station(path)
    assert first["station"]["revision"] == 1
    assert first["station"]["saved_at"]
    sc.save_station(_station())
    second = sc.load_station(path)
    assert second["station"]["revision"] == 2


def test_save_is_atomic_and_outside_package_tree(tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "config_dir", lambda: tmp_path)
    path = sc.save_station(_station())
    assert path == tmp_path / sc.STATION_FILE_NAME
    assert path.is_file()
    assert not list(tmp_path.glob("*.tmp"))
    assert path.parent == app_paths.config_dir()
    assert "mtkgui" not in path.parts


def test_load_rejects_wrong_schema_version(tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "config_dir", lambda: tmp_path)
    data = _station()
    data["schema_version"] = 2
    _write(tmp_path, data)
    with pytest.raises(sc.StationConfigError, match="schema_version"):
        sc.load_station()


def test_load_rejects_duplicate_console_names(tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "config_dir", lambda: tmp_path)
    data = _station(console=[
        {"name": "SER1", "kind": "serial", "params": {}},
        {"name": "SER1", "kind": "serial", "params": {}},
    ])
    _write(tmp_path, data)
    with pytest.raises(sc.StationConfigError, match="unique"):
        sc.load_station()


def test_load_recomputes_stale_capabilities(tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "config_dir", lambda: tmp_path)
    data = _station()
    data["capabilities"]["resources"]["rails"] = 0   # wrong -> stale
    _write(tmp_path, data)
    loaded = sc.load_station()
    assert loaded["_capabilities_stale"] is True
    assert loaded["capabilities"]["resources"]["rails"] == 12


def test_load_rejects_too_many_serial_channels(tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "config_dir", lambda: tmp_path)
    data = _station(console=[
        {"name": f"SER{i}", "kind": "serial", "params": {}}
        for i in range(1, 6)])
    _write(tmp_path, data)
    with pytest.raises(sc.StationConfigError, match="SER1..SER4"):
        sc.load_station()


def test_load_rejects_too_many_ssh_channels(tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "config_dir", lambda: tmp_path)
    data = _station(console=[
        {"name": "SSH1", "kind": "ssh", "params": {}},
        {"name": "SSH2", "kind": "ssh", "params": {}},
    ])
    _write(tmp_path, data)
    with pytest.raises(sc.StationConfigError, match="SSH supports at most SSH1"):
        sc.load_station()
