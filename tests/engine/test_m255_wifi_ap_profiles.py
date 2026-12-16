# -*- coding: utf-8 -*-
"""Equipment Wi-Fi AP profiles: storage migration, host autofill and FCT use."""
from __future__ import annotations

from mtkgui.engine import fct_exec, host_platform
from mtkgui.engine.fct_vars import build_static_variables
from mtkgui.wifi_ap_profiles import (
    active_profile,
    fill_equipment_from_host,
    normalize_profiles,
    remove_profile,
    set_active_profile,
    upsert_profile,
)


def test_legacy_single_ap_migrates_to_one_active_profile():
    ap = normalize_profiles({"ssid": "Old-AP", "password": "secret"})
    assert ap["ssid"] == "Old-AP"
    assert ap["password"] == "secret"
    assert ap["active_profile"] == "Old-AP"
    assert ap["profiles"] == [
        {"name": "Old-AP", "ssid": "Old-AP", "password": "secret"}]


def test_multiple_profiles_and_switching_keep_top_level_synced():
    ap = normalize_profiles({})
    ap = upsert_profile(ap, "Home-5G", "AP-5G", "pass-1",
                        make_active=True)
    ap = upsert_profile(ap, "Backup", "AP-2G", "pass-2",
                        make_active=False)
    assert [p["name"] for p in ap["profiles"]] == ["Home-5G", "Backup"]
    assert active_profile(ap)["ssid"] == "AP-5G"

    ap = set_active_profile(ap, "Backup")
    assert ap["active_profile"] == "Backup"
    assert ap["ssid"] == "AP-2G"
    assert ap["password"] == "pass-2"
    assert active_profile(ap)["name"] == "Backup"

    ap = remove_profile(ap, "Backup")
    assert ap["active_profile"] == "Home-5G"
    assert ap["ssid"] == "AP-5G"
    assert ap["password"] == "pass-1"


def test_editing_active_profile_does_not_get_reverted_by_stale_top_level():
    ap = {
        "ssid": "Old-SSID", "password": "old",
        "active_profile": "Main",
        "profiles": [{"name": "Main", "ssid": "Old-SSID",
                      "password": "old"},
                     {"name": "Backup", "ssid": "B", "password": "b"}],
    }
    ap["profiles"][0].update({"ssid": "New-SSID", "password": "new"})
    norm = normalize_profiles(ap)
    assert norm["ssid"] == "New-SSID"
    assert norm["password"] == "new"
    assert norm["profiles"][0]["ssid"] == "New-SSID"


def test_fill_equipment_from_host_fills_blanks_and_first_ap():
    configs = {
        "host_pc": {"groups": {
            "rj45": {"host_ip": "", "lan_port": "", "gateway": ""},
            "wifi": {"host_ip": "", "hotspot_ssid": "",
                     "hotspot_password": "", "adapter": ""},
            "bluetooth": {"host_name": "", "host_address": "",
                          "dut_name": "", "dut_address": ""},
        }},
        "router": {"groups": {
            "ethernet": {"router_ip": "", "gateway": ""},
            "ap": {"ssid": "", "password": ""},
        }},
    }
    changed = fill_equipment_from_host(configs, {
        "wifi_ip": "192.168.71.13",
        "wifi_ssid": "Home-5G",
        "wifi_port": "WLAN",
        "gateway": "192.168.71.1",
        "wifi_password": "wifi-secret",
        "bt_name": "HOSTPC",
        "bt_address": "00:11:22:33:44:55",
    })
    wifi = configs["host_pc"]["groups"]["wifi"]
    assert wifi["host_ip"] == "192.168.71.13"
    assert wifi["adapter"] == "WLAN"
    assert wifi["hotspot_ssid"] == "Home-5G"
    assert wifi["hotspot_password"] == "wifi-secret"
    assert configs["host_pc"]["groups"]["bluetooth"]["host_name"] == "HOSTPC"
    router = configs["router"]["groups"]
    assert router["ethernet"]["router_ip"] == "192.168.71.1"
    ap = router["ap"]
    assert ap["ssid"] == "Home-5G"
    assert ap["password"] == "wifi-secret"
    assert ap["profiles"] == [
        {"name": "Home-5G", "ssid": "Home-5G",
         "password": "wifi-secret"}]
    assert "Host PC Wi-Fi IP" in changed


def test_fill_does_not_overwrite_existing_active_ap_or_credentials():
    configs = {
        "host_pc": {"groups": {
            "wifi": {"host_ip": "10.0.0.2", "hotspot_ssid": "Old",
                     "hotspot_password": "keep"},
            "bluetooth": {},
        }},
        "router": {"groups": {
            "ethernet": {"router_ip": "10.0.0.1", "gateway": "10.0.0.1"},
            "ap": normalize_profiles({
                "ssid": "Old", "password": "keep",
                "active_profile": "Main",
                "profiles": [
                    {"name": "Main", "ssid": "Old", "password": "keep"},
                    {"name": "Backup", "ssid": "Spare",
                     "password": "spare-pw"},
                ],
            }),
        }},
    }
    fill_equipment_from_host(configs, {
        "wifi_ip": "10.0.0.99", "wifi_ssid": "Other",
        "gateway": "10.0.0.254", "wifi_password": "new-pw",
    })
    assert configs["host_pc"]["groups"]["wifi"]["host_ip"] == "10.0.0.2"
    assert configs["host_pc"]["groups"]["wifi"]["hotspot_password"] == "keep"
    ap = configs["router"]["groups"]["ap"]
    assert ap["ssid"] == "Old"
    assert ap["password"] == "keep"
    assert len(ap["profiles"]) == 2

    # Explicit Auto Detect refreshes addresses/SSID but keeps saved password
    # and the active AP choice.
    fill_equipment_from_host(configs, {
        "wifi_ip": "10.0.0.99", "wifi_ssid": "Other",
        "gateway": "10.0.0.254", "wifi_password": "new-pw",
    }, overwrite=True)
    wifi = configs["host_pc"]["groups"]["wifi"]
    assert wifi["host_ip"] == "10.0.0.99"
    assert wifi["hotspot_ssid"] == "Other"
    assert wifi["hotspot_password"] == "keep"
    assert configs["router"]["groups"]["ap"]["ssid"] == "Old"


def test_fct_vars_use_active_ap_profile():
    equipment = {
        "router": {"groups": {
            "ethernet": {"router_ip": "192.168.71.1",
                         "gateway": "192.168.71.1"},
            "ap": normalize_profiles({
                "ssid": "Old", "password": "old-pw",
                "active_profile": "Backup",
                "profiles": [
                    {"name": "Main", "ssid": "Old", "password": "old-pw"},
                    {"name": "Backup", "ssid": "New", "password": "new-pw"},
                ],
            }),
        }},
        "host_pc": {"groups": {"wifi": {"host_ip": "192.168.71.13"}}},
    }
    values = build_static_variables(equipment)
    assert values["router_ap_ssid"] == "New"
    assert values["router_ap_password"] == "new-pw"
    assert values["ssid"] == "New"
    assert values["password"] == "new-pw"
    assert values["router_ip"] == "192.168.71.1"


def test_deploy_rewrites_connect_wifi_from_active_profile(tmp_path=None):
    import tempfile
    from pathlib import Path
    base = Path(tempfile.mkdtemp(prefix="m255_"))
    script = base / "connect_wifi.sh"
    script.write_text(
        "AP_PROFILE_ROUTER_SSID='Old'\n"
        "AP_PROFILE_ROUTER_PASSWORD='old-pw'\n"
        "AP_PROFILE_HOTSPOT_SSID='Hot'\n"
        "AP_PROFILE_HOTSPOT_PASSWORD='hot-pw'\n",
        encoding="utf-8")
    rendered = fct_exec._render_connect_wifi_script(
        script.read_text(encoding="utf-8"),
        {"router_ap_ssid": "New AP", "router_ap_password": "new'pw"})
    assert "AP_PROFILE_ROUTER_SSID='New AP'" in rendered
    assert "AP_PROFILE_ROUTER_PASSWORD='new'\\''pw'" in rendered
    assert "AP_PROFILE_HOTSPOT_SSID='Hot'" in rendered
    assert "AP_PROFILE_HOTSPOT_PASSWORD='hot-pw'" in rendered

    temp_path, temp_dir = fct_exec._materialize_connect_wifi_file(
        str(script), {"router_ap_ssid": "New", "router_ap_password": "pw"})
    try:
        assert temp_dir
        assert Path(temp_path).name == "connect_wifi.sh"
        assert "AP_PROFILE_ROUTER_SSID='New'" in Path(temp_path).read_text(
            encoding="utf-8")
        # Original tracked script stays unchanged.
        assert "SSID='Old'" in script.read_text(encoding="utf-8")
    finally:
        import shutil
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


def test_wifi_rf_cfg_uses_active_profile():
    cfg = {
        "mode": "rssi_only",
        "ssid": "Old", "expected_ssid": "Old", "rssi_min": -70,
        "targets": [{"role": "AP", "ssid": "Old", "rssi_min": -70}],
    }
    fct_exec._apply_active_ap_wifi_cfg(cfg, {
        "router_ap_ssid": "New", "router_ap_password": "pw",
        "router_ip": "192.168.71.1",
    })
    assert cfg["ssid"] == "New"
    assert cfg["expected_ssid"] == "New"
    assert cfg["targets"][0]["ssid"] == "New"


def test_parse_wifi_profile_password_english_and_chinese():
    en = "    Key Content            : my-secret\n    Cost setting : Unrestricted"
    zh = "    关键内容               : 中文密码\n    成本设置 : 不受限制"
    assert host_platform.parse_wifi_profile_password(en) == "my-secret"
    assert host_platform.parse_wifi_profile_password(zh) == "中文密码"
    assert host_platform.parse_wifi_profile_password("no key here") == ""


def test_run_link_cmd_decodes_gbk_console_output(monkeypatch):
    import subprocess
    import types

    def fake_run(*_args, **_kwargs):
        return types.SimpleNamespace(
            stdout="默认网关 : 192.168.1.1\n".encode("gbk"), stderr=b"")
    monkeypatch.setattr(subprocess, "run", fake_run)
    out = host_platform.run_link_cmd("ipconfig")
    assert "默认网关" in out
    assert "192.168.1.1" in out