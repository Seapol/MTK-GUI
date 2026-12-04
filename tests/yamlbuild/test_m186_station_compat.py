# -*- coding: utf-8 -*-
"""M186 C: check_plan diffs a plan against the station (FCT-only plans
produce no instrument errors; a missing instrument / short resource /
fixture mismatch is an error; a missing console name is a warning) and
the load reports one ``Station compat:`` Event-Log line plus a single
Station Compatibility box only when errors exist."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from mtkgui import app_paths  # noqa: E402
from mtkgui import station_config as sc  # noqa: E402
from mtkgui.permissions import ROLE_SUPERVISOR  # noqa: E402


def _caps(instruments=None, resources=None, fixture=""):
    return {
        "capabilities": {
            "instruments": instruments or {},
            "resources": resources or {},
            "fixture": {"type": fixture},
            "peripherals": {},
        },
        "console": [],
    }


def _plan(power=0, source="adapter", fixture="", peripherals=None):
    return {
        "power_rows": [{"net": f"P{i}"} for i in range(power)],
        "clock_rows": [],
        "rails": {"rows": []},
        "source": source,
        "fixture": {"type": fixture},
        "peripherals": peripherals or {},
    }


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_fct_only_plan_has_no_instrument_errors():
    issues = sc.check_plan(_plan(power=0), [], _caps())
    assert not [i for i in issues if i.code.startswith("instrument.")]


def test_missing_daq973a_is_error():
    station = _caps(
        instruments={"u2355a": {"present": True},
                     "n5747a": {"present": True}},
        resources={"r_gnd_points": 10, "voltage_points": 10, "rails": 12},
        fixture="ATE")
    issues = sc.check_plan(_plan(power=1, fixture="ATE"), [], station)
    codes = [i.code for i in issues]
    assert "instrument.missing.daq973a" in codes


def test_short_power_points_is_error():
    station = _caps(
        instruments={"daq973a": {"present": True}},
        resources={"r_gnd_points": 1, "voltage_points": 1, "rails": 0},
        fixture="ATE")
    issues = sc.check_plan(_plan(power=2, fixture="ATE"), [], station)
    codes = [i.code for i in issues]
    assert "resource.short.r_gnd_points" in codes
    assert "resource.short.voltage_points" in codes


def test_fixture_type_mismatch_is_error():
    station = _caps(fixture="ATE")
    issues = sc.check_plan(_plan(power=0, fixture="Manual"), [], station)
    assert any(i.code == "fixture.type.mismatch" for i in issues)


def test_console_missing_is_warn():
    issues = sc.check_plan(_plan(power=0), ["SER1"], _caps())
    assert any(i.severity == "warn" and i.code == "console.missing.SER1"
               for i in issues)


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


def test_event_log_counts_ok_warn_error(window, monkeypatch):
    station = sc.default_station(
        {"daq973a": {"title": "DAQ973A"}},
        [{"name": "SER1", "kind": "serial", "params": {}}], "ATE")
    window._station_config = station
    window._yaml_config = {
        "console": [{"name": "SER1", "kind": "serial"},
                    {"name": "SER2", "kind": "serial"}]}
    logs: list[str] = []
    monkeypatch.setattr(window, "_append_event_log",
                        lambda text, level="INFO": logs.append(text))
    window._yaml_station_check()
    assert "Station compat: 1 ok / 1 warn / 0 error" in logs


def test_error_opens_one_station_compatibility_box(window, monkeypatch):
    calls: list[tuple] = []
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *a, **k: calls.append(a))
    window._yaml_station_issues = [
        sc.StationIssue("error", "instrument.missing.daq973a", "msg")]
    window._yaml_plan_errors = None
    window._prompt_product_info_after_load = False
    window._yaml_done()
    titles = [a[1] for a in calls if len(a) > 1]
    assert titles.count("Station Compatibility") == 1


def test_warning_does_not_open_a_second_box(window, monkeypatch):
    calls: list[tuple] = []
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *a, **k: calls.append(a))
    window._yaml_station_issues = [
        sc.StationIssue("warn", "console.missing.SER2", "msg")]
    window._yaml_plan_errors = None
    window._prompt_product_info_after_load = False
    window._yaml_done()
    titles = [a[1] for a in calls if len(a) > 1]
    assert "Station Compatibility" not in titles
