# -*- coding: utf-8 -*-
"""M193 audit closure: Functions tokens, station sections, credentials.

Covers audit IDs 19, 24, 27 and 32.  These are Qt-free unit tests.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from mtkgui import functions, station_config
from mtkgui.equipment_sections import (
    STATE_ABSENT,
    STATE_CONFIGURED,
    STATE_DEFERRED,
    section_of,
    setup_state,
    summarize,
)


# ------------------------------------------------------------------ ID 19
def test_sections_split_instruments_fixture_dut_peripherals():
    assert section_of("daq973a") == "instruments"
    assert section_of("control_board") == "fixture"
    assert section_of("dut") == "dut"
    assert section_of("router") == "peripherals"
    summary = summarize({
        "daq973a": {"fields": {"model": "DAQ973A"}},
        "control_board": {"deferred": True},
        "dut": {},
        "router": {"groups": {"enabled": {"enabled": True}}},
    })
    assert summary["instruments"]["states"][STATE_CONFIGURED] == 1
    assert summary["fixture"]["states"][STATE_DEFERRED] == 1
    assert summary["dut"]["states"][STATE_ABSENT] == 1
    assert summary["dut_top_level"] is True


def test_setup_state_prefers_explicit_marker():
    assert setup_state({"setup_state": "deferred", "fields": {"x": 1}}) \
        == STATE_DEFERRED
    assert setup_state({}) == STATE_ABSENT


# ------------------------------------------------------------------ ID 24
def test_functions_normalize_tokens_and_reject_unknown():
    assert functions.normalize_functions("ICT / FCT / flash") == [
        "ICT", "FCT", "FLASH"]
    assert functions.normalize_functions(["REPORTS", "cloud"]) == [
        "REPORTS", "CLOUD"]
    with pytest.raises(ValueError):
        functions.normalize_functions(["ICT", "nonsense"])


def test_project_functions_derived_from_workflow_and_explicit():
    project = {
        "test_workflow": {
            "overall_flow": [
                {"stage": "ICT", "enable": True},
                {"stage": "FCT", "enable": True},
                {"stage": "Flash FAT", "enable": True},
            ]
        }
    }
    assert functions.project_functions(project) == ["ICT", "FCT", "FLASH"]
    project["project"] = {"functions": ["FCT"]}
    assert functions.project_functions(project) == ["FCT"]


def test_validate_project_rejects_superset_with_missing_list():
    station = {"capabilities": {"functions": ["ICT", "FCT"]}}
    errors = functions.validate_project(
        {"project": {"functions": ["ICT", "FCT", "CLOUD"]}}, station)
    assert "missing CLOUD" in errors[0]
    assert "remove the unsupported stage" in errors[1]
    assert functions.validate_project(
        {"project": {"functions": ["ICT"]}}, station) == []


def test_station_capabilities_advertise_functions():
    station = station_config.default_station(
        {"daq973a": {"fields": {"model": "DAQ973A"}},
         "u2355a": {"fields": {"model": "U2355A"}}},
        [{"name": "SER1", "kind": "serial", "params": {}}], "ATE")
    assert "functions" in station["capabilities"]
    assert "ICT" in station["capabilities"]["functions"]
    assert "FCT" in station["capabilities"]["functions"]


# ------------------------------------------------------------------ ID 27
def test_station_ssh_never_persists_password():
    channels = station_config.console_channels_from_equipment({
        "host_pc": {"groups": {"ssh": {
            "host": "10.0.0.2", "port": "22", "user": "root",
            "password": "secret", "credential_ref": "station_ssh_ssh1"}}}})
    ssh = [ch for ch in channels if ch["kind"] == "ssh"][0]
    assert "password" not in ssh["params"]
    assert ssh["params"]["credential_ref"] == "station_ssh_ssh1"
    groups = station_config.console_groups_from_station({
        "console": [{"name": "SSH1", "kind": "ssh", "params": {
            "host": "10.0.0.2", "port": 22, "username": "root",
            "password": "secret", "credential_ref": "station_ssh_ssh1"}}]
    })
    assert "password" not in groups["ssh"]["ssh1"]
    assert groups["ssh"]["ssh1"]["credential_ref"] == "station_ssh_ssh1"


# ------------------------------------------------------------------ ID 32
def test_iron_rules_gate_exists_and_passes():
    repo = Path(__file__).resolve().parents[1]
    gate = repo / "tools" / "rules_gate.py"
    assert gate.is_file()
    import subprocess
    import sys
    result = subprocess.run([sys.executable, str(gate)], cwd=repo,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
