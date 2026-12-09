# -*- coding: utf-8 -*-
"""M197: node 04 landing - station resources without limits.

Covers the 2026-12-08 Node 04 decisions: station auto-load / refresh
keeps project values, the read-only availability check, the FCT group,
the Wi-Fi path and the removal of every ICT limit from node 04.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QCheckBox  # noqa: E402

from mtkgui import station_config  # noqa: E402
from mtkgui.gui.yamlbuild.station_resource import (  # noqa: E402
    RESOURCE_TOTALIZER,
    SOURCE_PSU,
    WIFI_PATH_HOST,
    WIFI_PATH_ROUTER,
    ClockRow,
    StationResource,
    PowerRow,
    RailRow,
    emit_station_resource,
    parse_station_resource,
)
from mtkgui.gui.yamlbuild.station_panel import (  # noqa: E402
    PERIPHERAL_LABELS,
    StationResourcePanel,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _station() -> dict:
    return {
        "station": {"id": "STATION-A", "host": "BENCH-01"},
        "equipment": {
            "host_pc": {
                "groups": {
                    "rj45": {"host_ip": "10.1.2.3"},
                    "wifi": {"host_ip": "10.1.2.4"},
                    "bluetooth": {
                        "host_name": "BENCH-01",
                        "host_address": "aa:bb:cc:dd:ee:ff",
                        "dut_name": "FRDM-IMX93",
                        "dut_address": "11:22:33:44:55:66",
                    },
                },
            },
            "fixture": {"port1": "301", "port2": "302",
                        "signals": {"relay": {"enabled": False}}},
            "peripherals": {
                "wifi": {"declared": True},
                "bt": {"declared": False},
                "router": {"declared": True},
            },
        },
    }


def _plan() -> StationResource:
    cfg = StationResource()
    cfg.check_run = False                 # deliberately not run
    cfg.source = SOURCE_PSU
    cfg.power_rows = [PowerRow(net="VDD_3V3", tp="TP1.1", nominal_v=3.3,
                               channel="daqm908a_1:1")]
    cfg.clock_rows = [ClockRow(net="CLK_32K", tp="TP20.1",
                               nominal_hz=32768,
                               resource=RESOURCE_TOTALIZER)]
    cfg.rails.rows = [RailRow(rail="VDD_3V3", nominal_v=3.3,
                              ai_channel="U2355A AI01", order=1)]
    cfg.peripherals.wifi = True
    cfg.peripherals.wifi_path = WIFI_PATH_HOST
    cfg.peripherals.dut_mac = "AA:BB:CC:DD:EE:01"
    return cfg


def test_availability_check_is_not_a_completion_gate(qapp):
    panel = StationResourcePanel()
    try:
        cfg = _plan()
        panel.set_values(cfg)
        assert panel.values().check_run is False
        ok, message = panel.validate()
        assert ok is True, message
        panel.btn_check.click()
        assert panel.values().check_run is True
        # the status probe is not a project edit and never locks the editor
        assert panel._dirty is False
        assert panel.rgnd_table.isEnabled()
        assert panel.ict_card.isEnabled()
    finally:
        panel.deleteLater()


def test_virtual_mode_answers_all_available(qapp):
    panel = StationResourcePanel()
    try:
        panel.set_virtual_mode(True)
        panel.btn_check.click()
        assert "virtual mode" in panel.lbl_check_status.text().lower()
        assert "all instruments available" in panel.lbl_check_status.text()
        assert panel.values().check_run is True
    finally:
        panel.deleteLater()


def test_station_load_mirrors_identity_and_keeps_the_plan(qapp):
    panel = StationResourcePanel(station_provider=_station)
    try:
        panel.set_values(_plan())
        panel.resize(*panel.PREFERRED_DIALOG_SIZE)
        panel.show()
        qapp.processEvents()
        assert panel.lbl_host_ip.text() == "10.1.2.3"
        assert panel.lbl_host_bt.text() == "AA:BB:CC:DD:EE:FF"
        assert panel.lbl_dut_target.text() == \
            "FRDM-IMX93 (11:22:33:44:55:66)"
        assert panel.lbl_router_state.text() == "available"
        # the station load must not overwrite the project plan
        assert panel.values().peripherals.wifi_path == WIFI_PATH_HOST
        assert panel.values().peripherals.dut_mac == "AA:BB:CC:DD:EE:01"
        assert panel.values().power_rows[0].nominal_v == 3.3
        # manual refresh re-reads the station and still keeps the plan
        panel._load_station(silent=False)
        assert panel.values().power_rows[0].nominal_v == 3.3
    finally:
        panel.deleteLater()


def test_wifi_path_round_trips_and_defaults_to_router():
    cfg = _plan()
    cfg.peripherals.wifi_path = WIFI_PATH_ROUTER
    out = parse_station_resource(emit_station_resource(cfg))
    assert out.peripherals.wifi_path == WIFI_PATH_ROUTER
    assert out.peripherals.dut_mac == "AA:BB:CC:DD:EE:01"
    # an unknown path falls back to the bench router, never to hotspot
    data = emit_station_resource(cfg)
    data["peripherals"]["wifi_path"] = "bogus"
    assert parse_station_resource(data).peripherals.wifi_path \
        == WIFI_PATH_ROUTER


def test_fct_group_holds_console_and_three_peripherals(qapp):
    panel = StationResourcePanel()
    try:
        assert panel.fct_group is not None
        assert panel.console_bar.parent() is not None
        assert panel.networking_bar.parent() is not None
        assert [key for key, _label in PERIPHERAL_LABELS] == \
            ["wifi", "bt", "router"]
        page = panel.page("periph")
        assert len(page.findChildren(QCheckBox)) == 3
        # DUT serial console is gone from Networking
        assert not hasattr(panel, "dut_console")
    finally:
        panel.deleteLater()


def test_node01_flags_gray_the_whole_ict_and_fct_groups(qapp):
    panel = StationResourcePanel()
    try:
        panel.set_flow_flags(False, True)
        assert not panel.ict_card.isEnabled()
        assert panel.fct_group.isEnabled()
        panel.set_flow_flags(True, False)
        assert panel.ict_card.isEnabled()
        assert not panel.fct_group.isEnabled()
    finally:
        panel.deleteLater()


def test_station_identity_reads_groups_and_legacy_scan_target():
    station = _station()
    identity = station_config.host_identity(station)
    assert identity["host_ip"] == "10.1.2.3"
    assert identity["host_bt_mac"] == "AA:BB:CC:DD:EE:FF"
    assert identity["dut_target"] == "FRDM-IMX93 (11:22:33:44:55:66)"
    legacy = {"equipment": {"host_pc": {"groups": {
        "bluetooth": {"scan_targets": "DUT-1 (AA:BB:CC:DD:EE:02)"}}}}}
    identity = station_config.host_identity(legacy)
    assert identity["dut_name"] == "DUT-1"
    assert identity["dut_address"] == "AA:BB:CC:DD:EE:02"
    assert identity["dut_target"] == "DUT-1 (AA:BB:CC:DD:EE:02)"


def test_node04_emits_no_limits_and_discards_legacy_limit_keys():
    cfg = _plan()
    out = emit_station_resource(cfg)
    assert "r_gnd_min_ohm" not in out["channels"]["power"][0]
    assert "min_v" not in out["channels"]["power"][0]
    assert "min_hz" not in out["channels"]["clock"][0]
    assert "min_v" not in out["channels"]["rails"]["rows"][0]
    # A hand-edited old limit key is ignored; 04 has no runtime field for it.
    old = emit_station_resource(cfg)
    old["channels"]["power"][0]["min_v"] = 3.297
    parsed = parse_station_resource(old)
    assert not hasattr(parsed.power_rows[0], "min_v")
    assert not hasattr(parsed.power_rows[0], "r_gnd_min_ohm")
