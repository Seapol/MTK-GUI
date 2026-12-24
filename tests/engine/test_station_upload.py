# -*- coding: utf-8 -*-
"""SharePoint station upload, history aggregation and session check."""
from __future__ import annotations

import io
import zipfile
from datetime import datetime

import yaml

from mtkgui.engine import session_check, station_upload, upload_history
from mtkgui.engine.uploader import FakeSharePoint


def _project(tmp_path, core, name, files=("DUT_PASS_1.pdf", "DUT_detail_1.csv")):
    folder = tmp_path / "DUT_Reports" / f"{core}_{name}" / "runs"
    folder.mkdir(parents=True, exist_ok=True)
    for index, filename in enumerate(files):
        (folder / filename).write_bytes(
            (f"%PDF-1.4 {core} " if filename.endswith(".pdf") else "a,b\n")
            .encode() + b"x" * (120 * (index + 1)))
    return {
        "core_id": core, "project_name": name, "path": str(folder),
        "enabled": True, "remote_folder": core,
    }


def _section(projects, remote="Station-A"):
    return {
        "site_url": "https://corp.sharepoint.com/sites/ict-reports",
        "remote_folder_name": remote,
        "projects": projects,
    }


def test_delta_zip_is_isolated_per_core_and_uploaded_under_station(tmp_path):
    projects = [_project(tmp_path / "a", "96317", "FRDM-IMX93"),
                _project(tmp_path / "b", "96624", "FRDM-IMX93")]
    fake = FakeSharePoint()
    history = tmp_path / "history.jsonl"
    manager = station_upload.StationUploadManager(
        _section(projects), state_dir=tmp_path / "state",
        transport_factory=lambda core: fake, history_file=history)

    result = manager.pack_and_upload_now(projects)

    assert result["action"] == "pack"
    assert result["ok"] is True
    assert result["zip_count"] == 2
    assert len(fake.uploaded) == 2
    for core in ("96317", "96624"):
        keys = [key for key in fake.uploaded if f"/{core}/" in key]
        assert len(keys) == 1
        key = keys[0]
        assert key.startswith("Station-A/")
        with zipfile.ZipFile(io.BytesIO(fake.uploaded[key])) as archive:
            names = archive.namelist()
            manifest = archive.read("manifest.txt").decode("utf-8")
        assert all(name.startswith(f"{core}/") or name == "manifest.txt"
                   for name in names)
        assert core in manifest
        other = "96624" if core == "96317" else "96317"
        assert other not in manifest
        assert len([n for n in names if n.endswith(".pdf")]) == 1

    # a second pack with no new files must send nothing
    fake.uploaded.clear()
    again = manager.pack_and_upload_now(projects)
    assert again["zip_count"] == 0
    assert again["projects"]
    assert all(row["status"] == "UP_TO_DATE"
               for row in again["projects"])
    assert not fake.uploaded

    records = upload_history.load_records(history)
    summary = upload_history.aggregate(records, "7d")
    assert summary["projects"] == 2
    assert summary["reports"] == 2
    # each Delta ZIP is one uploaded file in the history
    assert summary["files"] == 2
    assert summary["success_rate"] == 1.0
    assert summary["network_incidents"] == 0


def test_remote_folder_name_controls_destination(tmp_path):
    projects = [_project(tmp_path, "96317", "FRDM-IMX93")]
    fake = FakeSharePoint()
    manager = station_upload.StationUploadManager(
        _section(projects, remote="Line-3-Rack-02"),
        state_dir=tmp_path / "state",
        transport_factory=lambda core: fake,
        history_file=tmp_path / "history.jsonl")

    result = manager.sync_now(projects)

    assert result["ok"] is True
    assert all(key.startswith("Line-3-Rack-02/96317/")
               for key in fake.uploaded)


def test_time_presets_and_editable_hhmm():
    presets = station_upload.time_presets()
    assert len(presets) == 48
    assert presets[0] == "00:00"
    assert presets[1] == "00:30"
    assert presets[-1] == "23:30"
    assert "17:00" in presets
    assert station_upload.normalize_hhmm("17:25") == "17:25"
    assert station_upload.normalize_hhmm("7:5") == "07:05"
    assert not station_upload.hhmm_valid("24:00")
    assert not station_upload.hhmm_valid("12:60")


def test_push_scheme_round_trip_keeps_custom_time(tmp_path):
    section = {"push_scheme": {"scheme": "daily", "daily_time": "17:25",
                               "weekly_time": "17:25", "weekly_day": "Friday"}}
    path = tmp_path / "station.yaml"
    path.write_text(yaml.safe_dump({"sharepoint": section}), encoding="utf-8")
    assert station_upload.push_scheme(section)["daily_time"] == "17:25"
    assert station_upload.push_scheme(section)["weekly_time"] == "17:25"


def test_session_check_grey_yellow_red_and_manual_recovery():
    clock = {"now": 1000.0}
    cfg = {"enabled": True, "first_check_min": 15,
           "random_min_min": 10, "random_max_min": 15, "red_after": 3}
    machine = session_check.SessionCheckMachine(
        cfg, now=lambda: clock["now"], rand=lambda lo, hi: 1.0)

    machine.arm()
    assert machine.state["state"] == session_check.STATE_GREY
    assert machine.due(1000.0 + 15 * 60 - 1) is False
    assert machine.due(1000.0 + 15 * 60) is True

    machine.record_failure(error="timeout")
    assert machine.state["state"] == session_check.STATE_YELLOW
    assert machine.state["failures"] == 1
    assert machine.due(clock["now"] + 60) is True

    machine.record_failure(error="timeout")
    assert machine.state["state"] == session_check.STATE_YELLOW
    assert machine.state["failures"] == 2

    machine.record_failure(error="timeout")
    assert machine.state["state"] == session_check.STATE_RED
    assert machine.due(clock["now"] + 10 ** 7) is False

    # manual success (Sync / Pack / Test Connection) turns green and
    # restores the automatic schedule
    machine.record_success(manual=True)
    assert machine.state["state"] == session_check.STATE_GREEN
    assert machine.state["failures"] == 0
    assert machine.due(clock["now"] + 60) is True

    # a later failure starts again at yellow (not instantly red)
    machine.record_failure(error="network reset")
    assert machine.state["state"] == session_check.STATE_YELLOW
    assert machine.state["failures"] == 1


def test_session_check_defaults_and_range():
    cfg = session_check.SessionCheckMachine(
        {"red_after": 99, "random_min_min": 20,
         "random_max_min": 5}).config
    assert cfg["red_after"] == 10
    assert cfg["random_min_min"] == 20
    assert cfg["random_max_min"] == 20


def test_probe_connection_virtual_and_missing_address(tmp_path):
    assert station_upload.probe_connection(
        {"site_url": "https://corp.sharepoint.com/sites/ict-reports"},
        tmp_path, virtual=True)[0] is True
    ok, message = station_upload.probe_connection({}, tmp_path)
    assert ok is False
    assert "address" in message.lower()
