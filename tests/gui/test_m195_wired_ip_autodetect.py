# -*- coding: utf-8 -*-
"""M195: wired-IP Auto Detect on macOS and Windows.

The first M194 pass proved the dialog mapping but left the wired IP
empty on this Mac because its USB Ethernet port had no IPv4.  These
tests lock the platform probes that must work when a real wired
adapter is active: the Mac side skips inactive Ethernet ports and uses
the per-service router; the Windows side prefers the structured
``Get-NetIPConfiguration`` table and ignores virtual adapters.
"""
from __future__ import annotations

from mtkgui.engine import host_platform as hp


def test_parse_windows_network_table_rejects_virtual_and_picks_wired():
    table = (
        "vEthernet (Default Switch)|Hyper-V Virtual Ethernet Adapter|"
        "Unspecified|172.20.10.1|\n"
        "Ethernet|Realtek PCIe GbE Family Controller|802.3|"
        "192.168.1.10|192.168.1.1\n"
        "Wi-Fi|Intel(R) Wi-Fi 6 AX201 160MHz|Native 802.11|"
        "192.168.10.50|192.168.10.1\n"
    )
    info = hp.parse_windows_network_table(table)
    assert info["wired_ip"] == "192.168.1.10"
    assert info["wired_port"] == "Ethernet"
    assert info["wifi_ip"] == "192.168.10.50"
    assert info["wifi_port"] == "Wi-Fi"
    assert info["gateway"] == "192.168.1.1"


def test_detect_windows_uses_powershell_table(monkeypatch):
    table = (
        "Ethernet|Intel(R) Ethernet Connection I219-V|802.3|"
        "10.1.2.3|10.1.2.1\n"
        "Wi-Fi|Intel(R) Wi-Fi 6 AX201|Native 802.11|"
        "192.168.10.50|192.168.10.1\n"
    )
    monkeypatch.setattr(hp, "platform_key", lambda: "windows")

    def fake_run(cmd, timeout_s=15):
        if "Get-NetIPConfiguration" in cmd:
            return table
        if "netsh wlan" in cmd:
            return "SSID                   : MTK-AP\n"
        return ""

    monkeypatch.setattr(hp, "run_link_cmd", fake_run)
    info = hp.detect_host_network()
    assert info["wired_ip"] == "10.1.2.3"
    assert info["wired_port"] == "Ethernet"
    assert info["wifi_ip"] == "192.168.10.50"
    assert info["wifi_ssid"] == "MTK-AP"


def test_detect_windows_falls_back_to_ipconfig(monkeypatch):
    ipconfig = """
Ethernet adapter vEthernet (Default Switch):

    IPv4 Address. . . . . . . . . . . : 172.20.10.1
    Default Gateway . . . . . . . . . :

Ethernet adapter Ethernet:

    IPv4 Address. . . . . . . . . . . : 192.168.1.10
    Default Gateway . . . . . . . . . : 192.168.1.1
"""
    monkeypatch.setattr(hp, "platform_key", lambda: "windows")
    monkeypatch.setattr(
        hp, "run_link_cmd",
        lambda cmd, timeout_s=15: (
            "" if "Get-NetIPConfiguration" in cmd else
            ipconfig if cmd == "ipconfig" else ""))
    info = hp.detect_host_network()
    assert info["wired_ip"] == "192.168.1.10"
    assert info["wired_port"] == "Ethernet"
    assert info["gateway"] == "192.168.1.1"


def test_detect_mac_picks_active_wired_port_and_its_router(monkeypatch):
    ports = (
        "Hardware Port: Ethernet\nDevice: en5\n\n"
        "Hardware Port: USB 10/100/1000 LAN\nDevice: en7\n\n"
        "Hardware Port: Wi-Fi\nDevice: en0\n"
    )
    ifconfig = (
        "en5: flags=8863\n\tstatus: inactive\n"
        "en7: flags=8863\n\tinet 192.168.1.10 netmask 0xffffff00\n"
        "en0: flags=8863\n\tinet 192.168.10.122 netmask 0xffffff00\n"
    )
    outputs = {
        "networksetup -listallhardwareports": ports,
        "ifconfig": ifconfig,
        "route -n get default": "gateway: 192.168.10.1\n",
        "system_profiler SPAirPortDataType": "SSID: MTK-AP\n",
    }

    def fake_run(cmd, timeout_s=15):
        if "networksetup -getinfo" in cmd and "USB 10/100/1000 LAN" in cmd:
            return "IP address: 192.168.1.10\nRouter: 192.168.1.1\n"
        return outputs.get(cmd, "")

    monkeypatch.setattr(hp, "platform_key", lambda: "mac")
    monkeypatch.setattr(hp, "run_link_cmd", fake_run)
    info = hp.detect_host_network()
    assert info["wired_port"] == "en7"
    assert info["wired_ip"] == "192.168.1.10"
    assert info["gateway"] == "192.168.1.1"
    assert info["wifi_ip"] == "192.168.10.122"


def test_detect_mac_keeps_wired_port_blank_ip_when_no_cable(monkeypatch):
    ports = ("Hardware Port: USB 10/100/1000 LAN\nDevice: en5\n\n"
             "Hardware Port: Wi-Fi\nDevice: en0\n")
    outputs = {
        "networksetup -listallhardwareports": ports,
        "ifconfig": ("en5: flags=8863\n\tstatus: inactive\n"
                     "en0: flags=8863\n\tinet 192.168.10.122\n"),
        "route -n get default": "gateway: 192.168.10.1\n",
        "system_profiler SPAirPortDataType": "SSID: MTK-AP\n",
    }

    def fake_run(cmd, timeout_s=15):
        if "networksetup -getinfo" in cmd:
            return "IP address: none\nRouter: none\n"
        return outputs.get(cmd, "")

    monkeypatch.setattr(hp, "platform_key", lambda: "mac")
    monkeypatch.setattr(hp, "run_link_cmd", fake_run)
    info = hp.detect_host_network()
    assert info["wired_port"] == "en5"
    assert info["wired_ip"] == ""
    assert info["gateway"] == "192.168.10.1"
