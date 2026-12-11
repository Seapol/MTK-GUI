# -*- coding: utf-8 -*-
"""P3-B4 Modules D/E/F: rf_adapters unit tests (stubbed commands)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest

from mtkgui.engine.host_cli import HostCliRunner
from mtkgui.engine.rf_adapters import (
    BluetoothAdapter,
    PlatformBackendMissing,
    WifiAdapter,
    _backend_section,
    backend_key_for,
)


class StubRunner(HostCliRunner):
    """Scripted runner: maps command templates to canned outputs."""

    def __init__(self, script: dict) -> None:
        super().__init__(station_id="ST", user="t")
        self.script = script
        self.calls: list = []

    def run(self, template, params=None, **kw):    # noqa: D102
        cmd = template
        for k, v in (params or {}).items():
            cmd = cmd.replace("{{" + k + "}}", str(v))
        self.calls.append(cmd)
        exit_code, lines = self.script.get(cmd, (0, []))
        return self._make(cmd, lines, exit_code,
                          kw.get("regex_extracts"))

    @staticmethod
    def _make(cmd, lines, exit_code, regex_extracts=None):
        from mtkgui.engine.host_cli import HostCliResult
        from mtkgui.engine.host_cli import judge_keywords, extract_items
        verdict, reason = judge_keywords(lines, exit_code=exit_code)
        return HostCliResult(cmd, list(lines), exit_code, 0.0,
                             verdict, reason,
                             extract_items(lines, regex_extracts))


WIFI_CFG = {
    "wifi": {
        "mode": "full_stack",
        "expected_ssid": "DUT-AP",
        "password": "pw",
        "gateway": "192.168.1.1",
        "rssi_min": -70,
        "cmds": {
            "mac": {
                "list_networks_cmd": "networksetup -listpreferredwirelessnetworks en0",
                "remove_network_cmd": "networksetup -removepreferredwirelessnetwork en0 {{ssid}}",
                "connect_cmd": "networksetup -setairportnetwork en0 {{ssid}} {{password}}",
                "add_network_cmd": "networksetup -addpreferredwirelessnetwork en0 {{ssid}}",
                "rssi_cmd": "system_profiler SPAirPortDataType",
                "rssi_parse": r"Signal / Noise: (-?\d+) dBm",
                "ping_cmd": "ping -c {{count}} {{gateway}}",
            },
            "windows": {"_todo": "pending Windows acceptance"},
        },
    },
}

RSSI_OK = ("SSID: DUT-AP\n"
           "  Signal / Noise: -41 dBm")
RSSI_BAD = ("SSID: DUT-AP\n"
            "  Signal / Noise: -85 dBm")
PING_OK = ("20 packets transmitted, 20 received\n"
           "0.0% packet loss")


def _wifi_script():
    return {
        "networksetup -listpreferredwirelessnetworks en0":
            (0, ["Preferred networks on en0:", "HomeNet", "Office"]),
        "networksetup -removepreferredwirelessnetwork en0 HomeNet": (0, []),
        "networksetup -removepreferredwirelessnetwork en0 Office": (0, []),
        "networksetup -setairportnetwork en0 DUT-AP pw": (0, []),
        "networksetup -addpreferredwirelessnetwork en0 HomeNet": (0, []),
        "networksetup -addpreferredwirelessnetwork en0 Office": (0, []),
        "system_profiler SPAirPortDataType": (0, RSSI_OK.split("\n")),
        "ping -c 2 192.168.1.1": (0, PING_OK.split("\n")),
        "ping -c 20 192.168.1.1": (0, PING_OK.split("\n")),
    }


# ------------------------------------------------------------------ F: keys
def test_backend_key_mapping():
    assert backend_key_for("Darwin") == "mac"
    assert backend_key_for("Windows") == "windows"
    assert backend_key_for("Unknown") == "unknown"


def test_windows_todo_backend_raises_explicitly():
    with pytest.raises(PlatformBackendMissing):
        _backend_section(WIFI_CFG, "wifi", key="windows")


def test_missing_backend_raises_not_silent():
    cfg = {"wifi": {"cmds": {"mac": {"rssi_cmd": "x"}}}}
    with pytest.raises(PlatformBackendMissing):
        _backend_section(cfg, "bluetooth")


# ------------------------------------------------------------------ D: wifi
def test_wifi_full_stack_pass():
    r = StubRunner(_wifi_script())
    ad = WifiAdapter(WIFI_CFG, r)
    out = ad.run_test()
    assert out["verdict"] == "Pass"
    assert out["items"]["rssi"] == -41
    assert out["items"]["loss_pct"] == 0.0
    joined = "\n".join(r.calls)
    # competing networks removed then restored
    assert joined.count("removepreferredwirelessnetwork") == 2
    assert joined.count("addpreferredwirelessnetwork") == 2
    assert "system_profiler SPAirPortDataType" in joined
    assert "ping -c 20 192.168.1.1" in joined


def test_wifi_full_stack_rssi_fail():
    s = _wifi_script()
    s["system_profiler SPAirPortDataType"] = (0, RSSI_BAD.split("\n"))
    ad = WifiAdapter(WIFI_CFG, StubRunner(s))
    assert ad.run_test()["verdict"] == "Fail"


def test_wifi_full_stack_ping_loss_fail():
    s = _wifi_script()
    s["ping -c 20 192.168.1.1"] = (
        0, ["30.0% packet loss"])
    ad = WifiAdapter(WIFI_CFG, StubRunner(s))
    out = ad.run_test()
    assert out["verdict"] == "Fail"
    assert out["items"]["loss_pct"] == 30.0


def test_wifi_rssi_only_never_connects():
    cfg = {"wifi": dict(WIFI_CFG["wifi"], mode="rssi_only")}
    r = StubRunner({"system_profiler SPAirPortDataType":
                    (0, RSSI_OK.split("\n"))})
    ad = WifiAdapter(cfg, r)
    out = ad.run_test()
    assert out["verdict"] == "Pass" and out["items"]["rssi"] == -41
    joined = "\n".join(r.calls)
    assert "setairportnetwork" not in joined
    assert "ping" not in joined


def test_wifi_rssi_only_ssid_not_found():
    cfg = {"wifi": dict(WIFI_CFG["wifi"], mode="rssi_only")}
    ad = WifiAdapter(cfg, StubRunner({}))
    assert ad.run_test()["verdict"] == "Fail"


def test_wifi_iperf3_receiver_line_parsed():
    """iperf item must come from the RECEIVER summary line, not an
    intermediate interval row."""
    cfg = {"wifi": dict(WIFI_CFG["wifi"], iperf3=True,
                        iperf_timeout_s=20)}
    s = _wifi_script()
    s["iperf3 -c 127.0.0.1 -t 5 -O 1"] = (0, [
        "[  5]   0.00-1.00   sec  1.10 MBytes  9.2 Mbits/sec  0.1 ms",
        "- - - - - - - - - - - - - - - - - - - - - - - - -",
        "[ ID] Interval        Transfer     Bitrate",
        "[  5]   0.00-5.00   sec  55.0 MBytes  92.3 Mbits/sec  receiver",
        "iperf Done."])
    cfg["wifi"]["cmds"]["mac"]["iperf_cmd"] = "iperf3 -c {{ip}} -t 5 -O 1"
    ad = WifiAdapter(cfg, StubRunner(s))
    out = ad.run_test(test_vars={"dut_ip": "127.0.0.1"})
    assert out["items"]["throughput"] == "92.3"
    assert out["verdict"] == "Pass"          # iperf does not gate


def test_wifi_iperf3_disabled_is_absent():
    ad = WifiAdapter(WIFI_CFG, StubRunner(_wifi_script()))
    out = ad.run_test()
    assert "throughput" not in out["items"]


# ------------------------------------------- M162: gateway / ap_ip resolution
def test_wifi_gateway_falls_back_to_ap_ip():
    """The published v1.3.2 YAML names the AP ``ap_ip``, not ``gateway``.
    A config with only ``ap_ip`` must ping that address, not an empty
    target."""
    cfg = {"wifi": dict(WIFI_CFG["wifi"])}
    cfg["wifi"].pop("gateway", None)
    cfg["wifi"]["ap_ip"] = "192.168.4.1"
    s = _wifi_script()
    s["ping -c 20 192.168.4.1"] = (0, PING_OK.split("\n"))
    ad = WifiAdapter(cfg, StubRunner(s))
    out = ad.run_test()
    assert out["verdict"] == "Pass"
    assert out["items"]["loss_pct"] == 0.0
    assert "ping -c 20 192.168.4.1" in ad._runner.calls


def test_wifi_explicit_gateway_preferred_over_discovery():
    """An explicit ``gateway`` wins over ``ap_ip`` (and over the
    auto-discovery fallback) so the operator can override the AP."""
    cfg = {"wifi": dict(WIFI_CFG["wifi"])}
    cfg["wifi"]["gateway"] = "10.0.0.1"
    cfg["wifi"]["ap_ip"] = "192.168.4.1"
    cfg["wifi"]["cmds"]["mac"]["gateway_cmd"] = "route -n get default"
    cfg["wifi"]["cmds"]["mac"]["gateway_parse"] = r"gateway:\s+(\S+)"
    s = _wifi_script()
    s["route -n get default"] = (0, ["gateway: 10.9.8.7"])
    s["ping -c 20 10.0.0.1"] = (0, PING_OK.split("\n"))
    ad = WifiAdapter(cfg, StubRunner(s))
    out = ad.run_test()
    assert out["verdict"] == "Pass"
    # the explicit gateway is used, NOT the discovered 10.9.8.7
    assert "ping -c 20 10.0.0.1" in ad._runner.calls
    assert "ping -c 20 10.9.8.7" not in ad._runner.calls


#: captured ``netsh wlan show networks`` dump (English Windows) — a
#: text fixture, never a live call.
WINDOWS_NETSH_DUMP = """\
Interface name : Wi-Fi
There are 3 networks currently visible.

SSID 1 : NETGEAR
    Network type            : Infrastructure
    Authentication          : WPA2-Personal
    Encryption              : CCMP

SSID 2 : DUT-AP
    Network type            : Infrastructure
    Authentication          : Open
    Encryption              : None

SSID 3 : OfficeGuest
    Network type            : Infrastructure
    Authentication          : WPA2-Enterprise
    Encryption              : CCMP
"""


def test_record_competing_parses_only_real_ssids_from_netsh(monkeypatch):
    """A Windows ``netsh`` dump must yield only the ``SSID <n> :`` values
    (minus the DUT's own SSID), never the header / Authentication /
    Encryption rows - so the adapter never issues a delete+re-add for a
    bogus "SSID"."""
    import mtkgui.engine.rf_adapters as rf_adapters
    monkeypatch.setattr(rf_adapters, "backend_key_for",
                        lambda system=None: "windows")
    cfg = {
        "wifi": {
            "mode": "full_stack",
            "expected_ssid": "DUT-AP",
            "password": "pw",
            "gateway": "192.168.1.1",
            "rssi_min": -70,
            "cmds": {
                "windows": {
                    "list_networks_cmd": "netsh wlan show networks",
                    "list_networks_parse": "netsh",
                    "remove_network_cmd": "netsh wlan delete profile name={{ssid}}",
                    "connect_cmd": "netsh wlan connect name={{ssid}}",
                    "add_network_cmd": "cmd /c echo no-profile & exit 1",
                    "rssi_cmd": "netsh wlan show networks mode=bssid",
                    "rssi_parse": r"Signal\s*:\s*(\d+)%",
                    "ping_cmd": "ping -n {{count}} {{gateway}}",
                    "ping_loss_parse": r"\((\d+)% ?loss\)",
                },
            },
        },
    }
    script = {
        "netsh wlan show networks": (0, WINDOWS_NETSH_DUMP.split("\n")),
        "netsh wlan delete profile name=NETGEAR": (0, []),
        "netsh wlan delete profile name=OfficeGuest": (0, []),
        "netsh wlan connect name=DUT-AP": (0, []),
        "netsh wlan show networks mode=bssid": (
            0, ["SSID 1 : DUT-AP", "Signal : 80%"]),
        "ping -n 20 192.168.1.1": (0, ["Lost = 0 (0% loss)"]),
        "cmd /c echo no-profile & exit 1": (0, []),
    }
    ad = WifiAdapter(cfg, StubRunner(script))
    ad._record_competing()
    # only the two real competing SSIDs survive; the DUT's own is dropped
    assert ad._competing == ["NETGEAR", "OfficeGuest"]
    # restore re-adds only those two, never a bogus header/attribute row
    assert "netsh wlan delete profile name=DUT-AP" not in script


# ---------------------------------------------------------------- E: bt
BT_CFG = {
    "bluetooth": {
        "mode": "a2dp_sink",
        "expected_name": "JBL Pulse 5",
        "rssi_min": -70,
        "test_tone": "resources/test_tone.wav",
        "tone_start_s": 0,
        "tone_end_s": 6,
        "cmds": {
            "mac": {
                "scan_cmd": "blueutil --inquiry {{seconds}}",
                "addr_parse": r"address: ([0-9a-fA-F:-]{17})",
                "connect_cmd": "blueutil --connect {{addr}}",
                "verify_cmd": "blueutil --is-connected {{addr}}",
                "disconnect_cmd": "blueutil --disconnect {{addr}}",
                "rssi_cmd": "system_profiler SPBluetoothDataType",
                "rssi_parse": r"RSSI: (-?\d+)",
                "audio_switch_cmd": "switchaudio-output {{name}}",
                "tone_cmd": "afplay {{tone}}",
            },
            "windows": {"_todo": "pending Windows acceptance"},
        },
    },
}

INQUIRY_HIT = ("address: 40-c1-f6-84-8f-c5, name: JBL Pulse 5, "
               "RSSI: -55 dBm")


def test_bt_a2dp_sink_pass():
    """M45: a proven A2DP link + played tone is a Pass with no operator
    confirm item; the disconnect still runs last."""
    script = {
        "blueutil --inquiry 10": (0, [INQUIRY_HIT]),
        "blueutil --connect 40:c1:f6:84:8f:c5": (0, []),
        "blueutil --is-connected 40:c1:f6:84:8f:c5": (0, ["1"]),
        "system_profiler SPBluetoothDataType": (
            0, ["JBL Pulse 5", "RSSI: -55"]),
        "switchaudio-output JBL Pulse 5": (0, []),
        "afplay resources/test_tone.wav": (0, ["Success"]),
        "blueutil --disconnect 40:c1:f6:84:8f:c5": (0, []),
    }
    ad = BluetoothAdapter(BT_CFG, StubRunner(script))
    out = ad.run_test()
    assert out["verdict"] == "Pass"
    assert out["items"]["connected"] == 1
    assert "operator_confirmed" not in out["items"]
    calls = ad._runner.calls
    assert calls[-1].startswith("blueutil --disconnect")


def test_bt_a2dp_sink_no_operator_confirm():
    """M45: the A2DP tone step never pops an automatic operator confirm -
    the 'heard it' answer is the user's own Message row, so a False
    human_confirm hook must NOT fail the step."""
    asked: list = []
    script = {
        "blueutil --inquiry 10": (0, [INQUIRY_HIT]),
        "blueutil --connect 40:c1:f6:84:8f:c5": (0, []),
        "blueutil --is-connected 40:c1:f6:84:8f:c5": (0, ["1"]),
        "system_profiler SPBluetoothDataType": (0, ["RSSI: -55"]),
        "switchaudio-output JBL Pulse 5": (0, []),
        "afplay resources/test_tone.wav": (0, []),
        "blueutil --disconnect 40:c1:f6:84:8f:c5": (0, []),
    }
    ad = BluetoothAdapter(BT_CFG, StubRunner(script),
                          human_confirm=lambda q: asked.append(q) or False)
    out = ad.run_test()
    assert out["verdict"] == "Pass"
    assert asked == []                       # confirm hook never consulted
    assert out["items"]["tone_played"] == 1


def test_bt_a2dp_sink_not_found():
    ad = BluetoothAdapter(BT_CFG, StubRunner({}),
                          human_confirm=lambda q: True)
    out = ad.run_test()
    assert out["verdict"] == "Fail"
    assert any("not found" in l for l in out["lines"])


def test_bt_rssi_only_never_connects():
    cfg = {"bluetooth": dict(BT_CFG["bluetooth"], mode="rssi_only")}
    r = StubRunner({"blueutil --inquiry 10": (0, [INQUIRY_HIT])})
    out = BluetoothAdapter(cfg, r).run_test()
    assert out["verdict"] == "Pass" and out["items"]["rssi"] == -55
    joined = "\n".join(r.calls)
    assert "connect" not in joined
    assert "afplay" not in joined


class _SequenceRunner(StubRunner):
    """Inquiry returns queued lines on successive calls; other commands
    come from the static script."""

    def __init__(self, script, inquiry_sequence):
        super().__init__(script)
        self._inq = list(inquiry_sequence)

    def run(self, template, params=None, **kw):
        if "inquiry" in template:
            cmd = template
            for k, v in (params or {}).items():
                cmd = cmd.replace("{{" + k + "}}", str(v))
            self.calls.append(cmd)
            exit_code, lines = self._inq.pop(0)
            return self._make(cmd, lines, exit_code,
                              kw.get("regex_extracts"))
        return super().run(template, params, **kw)


def test_bt_inquiry_retries_then_hits():
    bt = dict(BT_CFG["bluetooth"], scan_retries=3)
    seq = [
        (0, ["address: aa-aa-aa-aa-aa-aa, name: Neighbour"]),   # miss
        (0, [INQUIRY_HIT]),                                      # hit
    ]
    script = {
        "blueutil --connect 40:c1:f6:84:8f:c5": (0, []),
        "blueutil --is-connected 40:c1:f6:84:8f:c5": (0, ["1"]),
        "system_profiler SPBluetoothDataType": (0, ["RSSI: -55"]),
        "switchaudio-output JBL Pulse 5": (0, []),
        "afplay resources/test_tone.wav": (0, []),
        "blueutil --disconnect 40:c1:f6:84:8f:c5": (0, []),
    }
    ad = BluetoothAdapter({"bluetooth": bt},
                          _SequenceRunner(script, seq),
                          human_confirm=lambda q: True)
    out = ad.run_test()
    assert out["verdict"] == "Pass"
    assert sum("inquiry" in c for c in ad._runner.calls) == 2


def test_bt_tone_plays_with_duration(tmp_path):
    """m32/M45: the tone_cmd renders the play duration (-t {{duration}})
    from ``tone_start_s`` / ``tone_end_s`` and the wav from ``test_tone``."""
    import wave

    src = tmp_path / "tone.wav"
    with wave.open(str(src), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(b"\x10\x00" * 48000)         # 6 s tone
    bt = dict(BT_CFG["bluetooth"], test_tone=str(src),
              tone_start_s=0, tone_end_s=6)
    bt["cmds"] = dict(bt["cmds"])
    bt["cmds"]["mac"] = dict(bt["cmds"]["mac"],
                             tone_cmd="afplay -t {{duration}} {{tone}}")
    script = {
        "blueutil --inquiry 10": (0, [INQUIRY_HIT]),
        "blueutil --connect 40:c1:f6:84:8f:c5": (0, []),
        "blueutil --is-connected 40:c1:f6:84:8f:c5": (0, ["1"]),
        "system_profiler SPBluetoothDataType": (0, ["RSSI: -55"]),
        "switchaudio-output JBL Pulse 5": (0, []),
        f"afplay -t 6 {src}": (0, []),
        "blueutil --disconnect 40:c1:f6:84:8f:c5": (0, []),
    }
    ad = BluetoothAdapter({"bluetooth": bt}, StubRunner(script))
    out = ad.run_test()
    assert out["verdict"] == "Pass"
    assert f"afplay -t 6 {src}" in ad._runner.calls


def test_bt_tone_sub_range_is_trimmed_to_a_temp_wav(tmp_path):
    """M45: a Start..End sub-range is cut out of the wav (stdlib wave) and
    ONLY that segment is handed to the host player."""
    import wave

    src = tmp_path / "src.wav"
    with wave.open(str(src), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(b"\x10\x00" * 8000)          # 1 s tone
    bt = dict(BT_CFG["bluetooth"], test_tone=str(src),
              tone_start_s=0.25, tone_end_s=0.75)
    bt["cmds"] = dict(bt["cmds"])
    bt["cmds"]["mac"] = dict(bt["cmds"]["mac"],
                             tone_cmd="afplay -t {{duration}} {{tone}}")
    script = {
        "blueutil --inquiry 10": (0, [INQUIRY_HIT]),
        "blueutil --connect 40:c1:f6:84:8f:c5": (0, []),
        "blueutil --is-connected 40:c1:f6:84:8f:c5": (0, ["1"]),
        "system_profiler SPBluetoothDataType": (0, ["RSSI: -55"]),
        "switchaudio-output JBL Pulse 5": (0, []),
        "blueutil --disconnect 40:c1:f6:84:8f:c5": (0, []),
    }
    runner = StubRunner(script)          # unknown afplay line -> exit 0
    out = BluetoothAdapter({"bluetooth": bt}, runner).run_test()
    assert out["verdict"] == "Pass"
    tone_call = next(c for c in runner.calls if c.startswith("afplay -t"))
    trimmed = tone_call.split()[-1]
    assert trimmed != str(src) and trimmed.endswith(".wav")
    assert not Path(trimmed).exists()     # temp segment deleted after play


def test_windows_full_stack_never_deletes_saved_profiles(monkeypatch):
    """Windows cannot re-add a profile without its WPA XML, so the
    adapter must leave the host profile store untouched."""
    import mtkgui.engine.rf_adapters as rf_adapters
    monkeypatch.setattr(rf_adapters, "backend_key_for",
                        lambda system=None: "windows")
    cfg = {
        "wifi": {
            "mode": "full_stack",
            "expected_ssid": "DUT-AP",
            "password": "pw",
            "gateway": "192.168.1.1",
            "rssi_min": -70,
            "cmds": {"windows": {
                "list_networks_cmd": "netsh wlan show networks",
                "list_networks_parse": "netsh",
                "remove_network_cmd": "netsh wlan delete profile name={{ssid}}",
                "connect_cmd": "netsh wlan connect name={{ssid}}",
                "add_network_cmd": "cmd /c echo no-profile & exit 1",
                "restore_competing": False,
                "rssi_cmd": "netsh wlan show networks mode=bssid",
                "rssi_parse": r"Signal\s*:\s*(\d+)%",
                "ping_cmd": "ping -n {{count}} {{gateway}}",
                "ping_loss_parse": r"\((\d+(?:\.\d+)?)% ?(?:loss|丢失)\)",
            }},
        },
    }
    script = {
        "netsh wlan show networks": (0, WINDOWS_NETSH_DUMP.split("\n")),
        "netsh wlan connect name=DUT-AP": (0, []),
        "netsh wlan show networks mode=bssid": (
            0, ["SSID 1 : DUT-AP", "Signal : 80%"]),
        "ping -n 20 192.168.1.1": (0, ["丢失 = 0 (0% 丢失)，"]),
    }
    runner = StubRunner(script)
    out = WifiAdapter(cfg, runner).run_test()
    assert out["verdict"] == "Pass"
    assert not any("delete profile" in call for call in runner.calls)
    assert not any("add profile" in call for call in runner.calls)


def test_wifi_connected_ssid_reads_current_association():
    """M222: a visible SSID is not an association; read the current one."""
    cfg = {"wifi": {"expected_ssid": "DUT-AP", "cmds": {"mac": {
        "connected_ssid_cmd": "netsh wlan show interfaces",
        "connected_ssid_parse": r"^\s*SSID\s*:\s*(\S.*)$",
    }}}}
    runner = StubRunner({"netsh wlan show interfaces": (
        0, ["    Name                   : WLAN",
            "    State                  : connected",
            "    SSID                   : DUT-AP",
            "    AP BSSID               : 11:22:33:44:55:66"])})
    ad = WifiAdapter(cfg, runner)
    assert ad._connected_ssid() == "DUT-AP"
