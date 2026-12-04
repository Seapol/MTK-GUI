# -*- coding: utf-8 -*-
"""M186-FIX A: *IDN? identities persist into the station file."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui import app_paths  # noqa: E402
from mtkgui import station_config  # noqa: E402
from mtkgui.project_config import (  # noqa: E402
    _equipment_from_yaml,
    equipment_to_yaml,
)
from mtkgui.permissions import ROLE_SUPERVISOR  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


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


def test_identify_saves_idn_into_station_capabilities(qapp, tmp_path,
                                                      monkeypatch, window):
    w = window
    w.equipment_page._idn_query = (
        lambda role: f"Keysight,{role.upper()},SN-{role},1.0")
    w.equipment_page._identify_instruments()
    w.save_station_config()
    loaded = station_config.load_station()
    instruments = loaded["capabilities"]["instruments"]
    for role in ("daq973a", "u2355a", "n5747a"):
        assert instruments[role]["model"] == role.upper()
        assert instruments[role]["serial"] == f"SN-{role}"
        assert instruments[role]["firmware"] == "1.0"


def _config_with_identity():
    return {
        "daq973a": {
            "title": "DAQ973A",
            "identified": {"present": True, "model": "DAQ973A",
                           "serial": "MY01", "firmware": "A.01"},
        },
    }


def test_station_identity_round_trips_through_equipment_from_yaml():
    configs = _equipment_from_yaml(_config_with_identity())
    assert configs["daq973a"]["identified"]["model"] == "DAQ973A"
    assert "identified" not in configs["daq973a"].get("groups", {})
    yaml_data = equipment_to_yaml(configs, include_identified=True)
    assert yaml_data["daq973a"]["identified"]["serial"] == "MY01"


def test_project_yaml_does_not_carry_identified():
    configs = _equipment_from_yaml(_config_with_identity())
    yaml_data = equipment_to_yaml(configs)
    assert "identified" not in yaml_data["daq973a"]
