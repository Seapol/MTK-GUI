# -*- coding: utf-8 -*-
"""M86 + M254c: SharePoint config / state store.

The connection section is station scoped (``sharepoint:`` in
``Station_Equipment_config.yaml``); only the shopfloor state stays under
``work/sharepoint/<PROJECT>/``.
"""
from __future__ import annotations

import json

import pytest
import yaml

from mtkgui import sharepoint_store as store
from mtkgui import station_config
from mtkgui.report_paths import clean_name, work_dir


@pytest.fixture(autouse=True)
def _project(monkeypatch, tmp_path):
    monkeypatch.setenv("MTKGUI_PROJECT", "M86-PROJ")
    monkeypatch.setenv("MTKGUI_WORK_DIR", str(tmp_path / "work"))
    # never touch the developer's real station file
    monkeypatch.setattr(station_config, "station_path",
                        lambda: tmp_path / "Station_Equipment_config.yaml")
    yield


def _station(tmp_path) -> dict:
    return yaml.safe_load(
        (tmp_path / "Station_Equipment_config.yaml").read_text(
            encoding="utf-8"))


def test_project_dir_is_under_work_sharepoint_and_project_key(tmp_path):
    path = store.project_dir()
    assert path == work_dir() / "sharepoint" / clean_name("M86-PROJ", "x")
    assert path.is_dir()
    assert store.config_path().parent == path
    assert store.state_path().name == "state.json"
    assert store.ledger_path().name == "upload_ledger.json"


def test_config_roundtrips_through_the_station_config(tmp_path):
    section = {"enabled": True, "site_url": "https://corp.example/ict",
               "upload_mode": "sync", "dest_segments": ["P", "ID"]}
    store.save_config(section)
    assert store.load_config() == section
    assert store.load_config() is not section
    # the station file keeps its own sections
    data = _station(tmp_path)
    assert data["schema_version"] == station_config.SCHEMA_VERSION
    assert data["station"]["id"]
    assert data["equipment"], "equipment must survive the config save"
    assert data["console"] is not None
    # the legacy per-project JSON is never written again
    assert not store.config_path().is_file()


def test_local_folder_never_lands_in_the_station_config(tmp_path):
    store.save_config({"site_url": "https://corp.example/ict",
                       "local_folder": "/tmp/reports"})
    assert store.load_config() == {"site_url": "https://corp.example/ict"}
    assert "local_folder" not in _station(tmp_path)["sharepoint"]


def test_existing_station_sections_are_preserved(tmp_path):
    path = tmp_path / "Station_Equipment_config.yaml"
    path.write_text(
        yaml.safe_dump({
            "schema_version": 1,
            "station": {"id": "STN-1", "host": "bench", "saved_at": "",
                        "revision": 7},
            "equipment": {"host_pc": {"label": "Host PC"}},
            "sections": {},
            "console": [{"name": "SER1", "kind": "serial", "params": {}}],
            "capabilities": {},
        }, sort_keys=False), encoding="utf-8")
    store.save_config({"site_url": "https://corp.example/ict"})
    data = _station(tmp_path)
    assert data["station"]["id"] == "STN-1"
    assert data["station"]["host"] == "bench"
    assert data["station"]["revision"] == 8
    assert data["equipment"] == {"host_pc": {"label": "Host PC",
                                             "setup_state": "absent"}}
    assert data["console"][0]["name"] == "SER1"
    assert data["sharepoint"]["site_url"] == "https://corp.example/ict"


def test_injected_config_path_is_a_plain_yaml_file(tmp_path):
    path = tmp_path / "sp_cfg.yaml"
    store.save_config({"site_url": "https://corp.example/ict"}, path=path)
    assert store.load_config(path) == {"site_url": "https://corp.example/ict"}
    assert yaml.safe_load(path.read_text(encoding="utf-8")) == {
        "sharepoint": {"site_url": "https://corp.example/ict"}}


def test_legacy_json_is_read_once_and_kept(tmp_path):
    store.config_path().write_text(
        json.dumps({"sharepoint": {"site_url": "legacy"}}),
        encoding="utf-8")
    assert store.load_config() == {"site_url": "legacy"}
    assert store.migrate_legacy_config() is True
    assert store.load_config() == {"site_url": "legacy"}
    assert store.config_path().is_file(), "the legacy file must stay"


def test_state_is_atomic_and_survives_truncated_file():
    store.save_state(light="ok", pending=["a.pdf"], last_result="OK")
    state = store.load_state()
    assert state["light"] == "ok"
    assert state["pending"] == ["a.pdf"]
    assert state["last_result"] == "OK"
    assert not store.state_path().with_suffix(".tmp").exists()

    store.state_path().write_text('{"light": "ok", "pending": [',
                                  encoding="utf-8")
    recovered = store.load_state()
    assert recovered["light"] == "off"
    assert recovered["pending"] == []


def test_identity_folder_is_never_empty(monkeypatch):
    monkeypatch.setattr(store.identity, "identity_prefix", lambda: "")
    monkeypatch.setattr(store.identity, "get_user", lambda: "")
    monkeypatch.setattr(store.identity, "get_station_id", lambda: "")
    assert store.identity_folder() == "operator"

    monkeypatch.setattr(store.identity, "identity_prefix",
                        lambda: "[ST|op]")
    name = store.identity_folder()
    assert name and "/" not in name and "\\" not in name
    assert "|" not in name and "[" not in name


def test_identity_folder_is_station_and_user(monkeypatch):
    monkeypatch.setattr(store.identity, "get_station_id",
                        lambda: "STATION-01")
    monkeypatch.setattr(store.identity, "get_user", lambda: "te01")
    assert store.identity_folder() == "STATION-01-te01"

    monkeypatch.setattr(store.identity, "get_user", lambda: "")
    assert store.identity_folder() == "STATION-01"

    monkeypatch.setattr(store.identity, "get_station_id", lambda: "")
    assert store.identity_folder() == "operator"

    monkeypatch.setattr(store.identity, "get_station_id", lambda: "ST:A|T")
    monkeypatch.setattr(store.identity, "get_user", lambda: "u/s")
    name = store.identity_folder()
    assert name
    assert not any(char in name for char in "[]|/\\:")


def test_legacy_module_config_is_migrated_once_and_kept(monkeypatch,
                                                        tmp_path):
    legacy = tmp_path / "legacy" / "sharepoint_upload.json"
    legacy.parent.mkdir()
    legacy.write_text(json.dumps({"sharepoint": {"site_url": "old",
                                                 "enabled": True}}),
                      encoding="utf-8")
    monkeypatch.setattr(store, "LEGACY_CONFIG", legacy)

    assert store.migrate_legacy_config() is True
    assert store.load_config() == {"site_url": "old", "enabled": True}
    assert legacy.is_file(), "the legacy file must stay in place"
    assert store.migrate_legacy_config() is False       # only once
    assert _station(tmp_path)["sharepoint"] == {"site_url": "old",
                                                "enabled": True}
