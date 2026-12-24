# -*- coding: utf-8 -*-
"""Host PC platform abstraction for the FCT host-side steps (m23).

The production deployment host is a WINDOWS PC; the FCT host-side RF
logic was developed on macOS.  This module is the SINGLE entry point
the executors use instead of hard-coding the mac command tables:

* :func:`platform_key` - ``platform.system()`` -> the rf_adapters YAML
  backend key (``mac`` / ``windows`` / ``linux``);
* :func:`host_lan_ip` - best-effort Host LAN IPv4 with Darwin, Linux
  AND Windows branches (PowerShell ``Get-NetIPAddress``, ``ipconfig``
  fallback) - moved verbatim from ``fct_exec``;
* :func:`wifi_backend_cmds` / :func:`bt_backend_cmds` - the per-platform
  command table (rf_adapters format) selected by :func:`platform_key`;
* :func:`windows_capabilities` - declares what really works on a
  Windows deployment host (acceptance report source of truth);
* :func:`signal_quality` / :func:`percent_to_rssi_dbm` /
  :func:`wifi_link_probe_cmds` / :func:`run_link_cmd` /
  :func:`probe_host_ap_link` - the M31 "Test Host PC <-> Hotspot AP
  connection" helper set.

Signal-quality thresholds (dBm): Excellent >= -50, Good >= -60,
Weak >= -70, Bad >= -80, No Signal < -80 or no association.
The Windows ``Signal %`` -> dBm approximation is ``pct // 2 - 100``
(``netsh`` exposes no dBm; the mapping is documented as approximate).

Windows Wi-Fi uses the built-in ``netsh wlan`` family (no external
tools).  The RSSI source is ``netsh wlan show networks mode=bssid``
whose ``Signal`` line is a PERCENTAGE (0-100) of an ideal link, not
dBm - the documented approximation: the SSID-is-found + percentage
criterion is still a valid PASS gate.  M49b: the FCT Wi-Fi / Bluetooth
RSSI steps bypass this table entirely and scan on the HOST PC through
:mod:`mtkgui.engine.host_rf` (lswifi on Windows, CoreWLAN on macOS,
bleak for BLE on both).  Windows still has NO classic-Bluetooth pair /
A2DP command-line interface, so :func:`bt_backend_cmds` raises
:class:`PlatformBackendMissing` with explicit user guidance - never a
silent PASS, never a traceback.
"""
from __future__ import annotations

import re
import threading

from .rf_adapters import PlatformBackendMissing, backend_key_for

__all__ = [
    "platform_key", "host_lan_ip", "is_lan_ipv4", "wifi_backend_cmds",
    "bt_backend_cmds", "windows_capabilities", "signal_quality",
    "percent_to_rssi_dbm", "wifi_link_probe_cmds", "run_link_cmd",
    "wifi_detect_cmds", "detect_current_wifi", "parse_current_wifi",
    "probe_host_ap_link", "host_bt_status_cmd", "host_bt_devices_cmd",
    "host_bt_scan_cmd", "host_bt_identity", "parse_bt_status",
    "parse_bt_devices", "format_bt_scan_result",
    # M41: DUT network setup + SSH diagnosis
    "parse_dut_ip", "wifi_driver_ready",
    "ping_cmd", "ping_host", "tcp_port_open", "serial_port_devices",
    # M65: wired / wireless network module helpers
    "parse_ipconfig", "parse_mac_hardware_ports", "parse_ifconfig_addresses",
    "parse_mac_default_gateway", "detect_host_network",
    "parse_windows_network_table", "parse_mac_hardware_port_list",
    "parse_mac_service_network",
    "parse_hostednetwork_status", "hostednetwork_status",
    "parse_hostednetwork_supported", "hostednetwork_supported",
    "hotspot_start_commands", "hotspot_stop_command", "start_hotspot",
    "stop_hotspot", "test_router_gateway",
    # M196: Equipment page Wi-Fi / Bluetooth scan + connect helpers
    "parse_wifi_scan", "scan_nearby_wifi", "connect_host_wifi",
    "wait_for_wifi_ip", "parse_bt_device_records", "scan_host_bluetooth",
    "split_bt_target",
]


def platform_key() -> str:
    """``platform.system()`` -> rf_adapters backend key."""
    import platform
    return backend_key_for(platform.system())


def is_lan_ipv4(tok: str) -> bool:
    """True when `tok` is a usable unicast LAN IPv4 (moved from
    fct_exec._is_lan_ipv4)."""
    parts = str(tok).strip(".").split(".")
    if len(parts) != 4:
        return False
    for p in parts:
        if not p.isdigit() or not 0 <= int(p) <= 255:
            return False
    a, b = int(parts[0]), int(parts[1])
    if a == 127 or (a == 169 and b == 254) or a == 0:
        return False
    return True


def host_lan_ip(ctx) -> str:
    """Best-effort Host PC LAN IPv4 (the iperf server address the DUT
    client connects to).  Darwin: ``ipconfig getifaddr`` on en0/en1/en2;
    Windows: PowerShell ``Get-NetIPAddress`` with an ``ipconfig`` parse
    fallback; Linux: ``hostname -I`` / ``ip -4 addr``.  Logs the winning
    command through `ctx.log`."""
    import platform
    import subprocess
    system = platform.system()
    if system == "Darwin":
        tries = [["ipconfig", "getifaddr", ifc]
                 for ifc in ("en0", "en1", "en2")]
    elif system == "Windows":
        tries = [
            ["powershell", "-NoProfile", "-Command",
             "Get-NetIPAddress -AddressFamily IPv4 | "
             "Where-Object {$_.IPAddress -notmatch '^127\\.' -and "
             "$_.IPAddress -notmatch '^169\\.254'} | "
             "Select-Object -ExpandProperty IPAddress"],
            ["ipconfig"],
        ]
    else:
        tries = [["hostname", "-I"], ["ip", "-4", "addr"]]
    for cmd in tries:
        try:
            out = subprocess.run(cmd, capture_output=True, text=True,
                                 timeout=5).stdout.split()
        except Exception:                   # noqa: BLE001
            continue
        for tok in out:
            if is_lan_ipv4(tok):
                ctx.log(f"host iperf server IP: {tok} ({' '.join(cmd)})")
                return tok
    return ""


def wifi_backend_cmds() -> dict:
    """The rf_adapters Wi-Fi command table for THIS platform."""
    from .fct_test_runner import WIFI_MAC_CMDS, WIFI_MAC_CMDS_WINDOWS
    key = platform_key()
    if key == "mac":
        return dict(WIFI_MAC_CMDS)
    if key == "windows":
        return dict(WIFI_MAC_CMDS_WINDOWS)
    raise PlatformBackendMissing(
        "rf.wifi: no built-in Linux host-side Wi-Fi command table; "
        "configure a 'linux' backend in the product YAML.")


def wifi_ping_loss_re() -> str:
    """The ping loss token for THIS platform (M221).

    Windows localises "loss" to "丢失" on a Chinese host.  Every caller
    that parses a ping must use the backend token, not the generic
    English regex, or a healthy link silently falls back to 100% loss.
    """
    return wifi_backend_cmds().get("ping_loss_parse", PING_LOSS_RE)


def bt_backend_cmds() -> dict:
    """The rf_adapters Bluetooth command table for THIS platform.

    Windows has NO built-in classic-BT RSSI / A2DP CLI: raise the
    explicit PlatformBackendMissing (fct_exec turns it into an ERROR
    verdict with user guidance) - no silent PASS, no traceback."""
    from .fct_test_runner import BT_MAC_CMDS
    key = platform_key()
    if key == "mac":
        return dict(BT_MAC_CMDS)
    if key == "windows":
        raise PlatformBackendMissing(
            "rf.bluetooth: Windows has no built-in classic-Bluetooth "
            "RSSI/A2DP command-line interface; install a command-line "
            "scanner (e.g. BluetoothCL) and add a 'windows' backend, "
            "or run this Bluetooth step on macOS.")
    raise PlatformBackendMissing(
        "rf.bluetooth: no built-in Linux host-side Bluetooth command "
        "table; configure a 'linux' backend in the product YAML.")


def windows_capabilities() -> dict:
    """What really works on a Windows deployment host (per operation:
    ``ok`` + the command used, or ``ok: False`` + the user guidance).
    Source of truth for reports/m23_host_platform_acceptance.txt."""
    return {
        "host_lan_ip": {"ok": True,
                        "cmd": "Get-NetIPAddress (ipconfig fallback)"},
        "host_cli": {"ok": True,
                     "note": "_run_host_cli already picks "
                             "host_cmd_windows on win32 (unchanged)"},
        "wifi_scan": {"ok": True, "cmd": "netsh wlan show networks"},
        "wifi_connect": {"ok": True,
                         "cmd": "netsh wlan connect",
                         "note": "profile must already exist (first "
                                 "connect stores it); explicit add "
                                 "needs a profile XML - unsupported"},
        "wifi_rssi": {"ok": True, "cmd": "netsh wlan show networks "
                                         "mode=bssid",
                      "note": "Signal is a PERCENTAGE (0-100), not "
                              "dBm - documented approximation; "
                              "percentage-only criterion is a valid "
                              "PASS gate"},
        "wifi_gateway": {"ok": True, "cmd": "Get-NetIPConfiguration"},
        "wifi_ping": {"ok": True, "cmd": "ping -n {{count}} {{gateway}}"},
        "wifi_iperf": {"ok": True,
                       "note": "iperf3.exe via host_cmd_windows"},
        "bt_scan_rssi": {"ok": True, "cmd": "bleak (WinRT BLE scan)",
                         "note": "M49b: the RSSI step scans BLE "
                                 "broadcasts through bleak; classic-BT "
                                 "pair / A2DP stay unsupported"},
        "bt_pair_connect": {"ok": False,
                            "hint": "Windows has no classic-BT pair / "
                                    "connect CLI - explicit "
                                    "PlatformBackendMissing ERROR, no "
                                    "silent PASS (run pair/connect on "
                                    "macOS)"},
        "bt_a2dp_tone": {"ok": False,
                         "hint": "Windows exposes no A2DP source "
                                 "switch/play CLI; run the tone step "
                                 "on macOS"},
    }


def signal_quality(rssi_dbm) -> str:
    """Map an associated RSSI (dBm, or ``None`` when not associated) to
    a human Signal Quality tier.

    Thresholds (dBm): Excellent >= -50, Good >= -60, Weak >= -70,
    Bad >= -80, No Signal < -80 or ``None`` (no association)."""
    if rssi_dbm is None:
        return "No Signal"
    try:
        value = float(rssi_dbm)
    except (TypeError, ValueError):
        return "No Signal"
    if value >= -50:
        return "Excellent"
    if value >= -60:
        return "Good"
    if value >= -70:
        return "Weak"
    if value >= -80:
        return "Bad"
    return "No Signal"


def percent_to_rssi_dbm(pct: int) -> int:
    """Approximate a 0-100% Windows ``netsh`` signal strength as dBm.

    Linear approximation of the quality band: ``pct // 2 - 100``.
    Documented as approximate only (``netsh`` exposes no dBm)."""
    return int(pct) // 2 - 100


def wifi_link_probe_cmds() -> dict:
    """The Host PC <-> AP connection-test command table for THIS platform.

    Unlike :func:`wifi_backend_cmds` (Windows reports every visible
    network via ``mode=bssid``), the connection test needs the CURRENT
    association RSSI, so Windows uses ``netsh wlan show interfaces``
    (Signal %) here.  ``ping_cmd`` carries a ``{}`` gateway placeholder."""
    key = platform_key()
    if key == "mac":
        return {
            "rssi_cmd": "system_profiler SPAirPortDataType",
            "rssi_is_percent": False,
            "rssi_dbm_parse": r"Signal / Noise: (-?\d+) dBm",
            "rssi_pct_parse": None,
            "ping_cmd": "ping -c 3 {}",
        }
    if key == "windows":
        return {
            "rssi_cmd": "netsh wlan show interfaces",
            "rssi_is_percent": True,
            "rssi_dbm_parse": None,
            "rssi_pct_parse": r"Signal\s*:\s*(\d+)%",
            "ping_cmd": "ping -n 3 {}",
        }
    raise PlatformBackendMissing(
        "rf.wifi connection test: no built-in Linux host-side command "
        "table; configure a 'linux' backend in the product YAML.")


def _decode_console_output(data: bytes) -> str:
    """Decode Windows console bytes without reader-thread tracebacks.

    Python's UTF-8 mode makes ``text=True`` assume UTF-8, while Windows
    tools such as ipconfig/netsh emit the active console code page
    (CP936 on a Chinese host).  Try UTF-8 first for PowerShell output,
    then the locale code page / GB18030, and finally replace leftovers.
    """
    raw = data or b""
    if not raw:
        return ""
    for encoding in ("utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    try:
        import locale
        return raw.decode(locale.getencoding() or "utf-8",
                          errors="replace")
    except Exception:                     # noqa: BLE001 - best effort
        return raw.decode("utf-8", errors="replace")


# Per-thread cancellation flag used by background GUI probes (Equipment
# Auto Detect, instrument scans).  A worker sets its own Event before
# running its callable; closing the owning widget can then stop a blocking
# host command immediately instead of destroying a live QThread.
_LINK_CANCEL = threading.local()


def set_link_cancel_event(event):
    """Install (or clear with ``None``) the current thread's cancel event."""
    previous = getattr(_LINK_CANCEL, "event", None)
    _LINK_CANCEL.event = event
    return previous


def _cancel_event():
    return getattr(_LINK_CANCEL, "event", None)


def _kill_command_tree(proc) -> None:
    """Kill a timed-out/cancelled shell command including its children."""
    import os
    import signal
    import subprocess
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, timeout=2)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except Exception:                     # noqa: BLE001 - best effort
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.communicate(timeout=1)
    except Exception:                     # noqa: BLE001
        pass


def run_link_cmd(cmd_line: str, timeout_s: int = 15) -> str:
    """Run a host-side shell command and return its stdout+stderr text.

    A single module-level subprocess wrapper so the connection probe
    (and its unit tests) `monkeypatch` this one entry point instead of
    reaching into subprocess directly.

    When the calling thread has a cancel event (GUI background probe),
    the command runs in its own process group and is killed as soon as
    the event is set.  Plain callers keep the original ``subprocess.run``
    path (including its monkeypatch-friendly behaviour in tests).
    """
    import subprocess
    import time

    cancel = _cancel_event()
    if cancel is None:
        try:
            proc = subprocess.run(cmd_line, shell=True, capture_output=True,
                                  timeout=timeout_s)
        except Exception as exc:          # noqa: BLE001 - the text is the
            return f"ERROR: {exc}"        # probe's real error message
        stdout = _decode_console_output(proc.stdout or b"")
        stderr = _decode_console_output(proc.stderr or b"")
        return stdout + "\n" + stderr

    import os
    try:
        kwargs = {"start_new_session": True} if os.name != "nt" else {}
        proc = subprocess.Popen(cmd_line, shell=True,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, **kwargs)
    except Exception as exc:              # noqa: BLE001
        return f"ERROR: {exc}"
    deadline = time.monotonic() + max(0.1, float(timeout_s))
    while True:
        try:
            out, err = proc.communicate(timeout=0.1)
            break
        except subprocess.TimeoutExpired:
            if cancel.is_set():
                _kill_command_tree(proc)
                return "ERROR: cancelled"
            if time.monotonic() >= deadline:
                _kill_command_tree(proc)
                return f"ERROR: command timed out after {timeout_s}s"
    stdout = _decode_console_output(out or b"")
    stderr = _decode_console_output(err or b"")
    return stdout + "\n" + stderr


def _ping_has_reply(out: str) -> bool:
    """True when the ping output indicates at least one reply."""
    import re
    low = out.lower()
    m = re.search(r"received\s*=\s*(\d+)", low)   # Windows
    if m:
        return int(m.group(1)) > 0
    m = re.search(r"(\d+)\s+packets? received", low)  # mac / Linux
    return bool(m) and int(m.group(1)) > 0


# ---------------------------------------------------------------------------
# M40 Wi-Fi auto-detect: the Wi-Fi the Host PC is CURRENTLY associated to
# IS the Hotspot AP under test (Host PC <-> AP <-> DUT on one segment).
# ---------------------------------------------------------------------------
def wifi_detect_cmds() -> dict:
    """The current-association detect command table for THIS platform.

    ``ip_cmd`` carries an ``{iface}`` placeholder on macOS (the interface
    name comes from the ``system_profiler`` text); Windows derives the
    IPv4 AND the default gateway from one ``ipconfig`` run."""
    key = platform_key()
    if key == "mac":
        return {
            "assoc_cmd": "system_profiler SPAirPortDataType",
            "ip_cmd": "ipconfig getifaddr {iface}",
            "gateway_cmd": "route -n get default",
        }
    if key == "windows":
        return {
            "assoc_cmd": "netsh wlan show interfaces",
            "ip_cmd": "ipconfig",
            "gateway_cmd": "",
        }
    raise PlatformBackendMissing(
        "wifi auto-detect: no built-in Linux host-side command table; "
        "configure a 'linux' backend in the product YAML.")


def parse_mac_wifi(assoc_text: str) -> tuple:
    """``(ssid, iface)`` from ``system_profiler SPAirPortDataType`` text.

    The interface block that carries ``Current Network Information:``
    is the associated one; its first indented ``<ssid>:`` child is the
    SSID.  Missing / disconnected -> ``(None, None)``."""
    ifaces_indent = None
    iface_indent = None
    cur_iface = None
    in_current = False
    current_indent = None
    for raw in str(assoc_text or "").splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        indent = len(raw) - len(raw.lstrip())
        if stripped == "Interfaces:":
            ifaces_indent = indent
            iface_indent = None
            continue
        if ifaces_indent is None:
            continue
        if iface_indent is None:
            if stripped.endswith(":"):
                iface_indent = indent
                cur_iface = stripped[:-1].strip()
            continue
        if indent == iface_indent:
            cur_iface = (stripped[:-1].strip()
                         if stripped.endswith(":") else None)
            in_current = False
            continue
        if stripped == "Current Network Information:":
            in_current = True
            current_indent = indent
            continue
        if in_current:
            if indent <= current_indent:
                in_current = False
                continue
            if stripped.endswith(":"):
                return stripped[:-1].strip(), cur_iface
    return None, None


def _parse_win_ssid(assoc_text: str):
    """Current SSID from ``netsh wlan show interfaces`` (``SSID : x``;
    the ``BSSID`` line never matches - the regex is anchored)."""
    import re
    m = re.search(r"^\s*SSID\s*:\s*(.+)$", str(assoc_text or ""),
                  re.MULTILINE)
    return m.group(1).strip() if m else None


def _assoc_ssid(assoc_text: str):
    """Current association SSID for the RUNNING platform."""
    if platform_key() == "windows":
        return _parse_win_ssid(assoc_text)
    return parse_mac_wifi(assoc_text)[0]


_IPV4_RE = r"([0-9]{1,3}(?:\.[0-9]{1,3}){3})"

#: Windows adapter names that must never win the wired Auto Detect:
#: virtual switches, VPN/TAP clients, loopback and Bluetooth PAN.
_VIRTUAL_ADAPTER_RE = re.compile(
    r"vEthernet|hyper-v|virtual|vmware|virtualbox|docker|tailscale|zerotier|"
    r"vpn|tap[- ]|wintun|npcap|loopback|bluetooth|wan miniport|"
    r"wi-fi direct|hosted network|teredo|isatap", re.I)


def parse_wifi_profile_password(text: str) -> str:
    """Extract ``Key Content`` / ``关键内容`` from ``netsh wlan show profile``.

    Localised Windows builds use different labels for surrounding fields,
    but the key value line is consistently ``Key Content`` (or 关键内容 on
    Chinese Windows).  Missing / empty key stays ``""``.
    """
    import re
    match = re.search(
        r"^\s*(?:Key\s+Content|关键内容|Schlüsselinhalt)\s*:\s*(.*?)\s*$",
        str(text or ""), re.I | re.M)
    return match.group(1).strip() if match else ""


def read_wifi_password(ssid: str) -> str:
    """Best-effort read of the stored password for *ssid* on this host.

    Windows: ``netsh wlan show profile name="<ssid>" key=clear`` (works
    when the profile belongs to the current user / elevated session).
    macOS: keychain lookup via ``security find-generic-password``.
    Returns ``""`` when unavailable - callers never invent a password.
    """
    import shlex
    ssid = str(ssid or "").strip()
    if not ssid:
        return ""
    key = platform_key()
    if key == "windows":
        safe = ssid.replace('"', '\\"')
        out = run_link_cmd(
            f'netsh wlan show profile name="{safe}" key=clear')
        return parse_wifi_profile_password(out)
    if key == "mac":
        # Never shell out to ``security find-generic-password`` here:
        # macOS may answer with a system-Keychain authorization dialog
        # (seen as repeated security prompts when pytest opens the
        # Equipment page).  Background probes must stay non-interactive;
        # the password can be typed manually in the Wi-Fi dialog.
        return ""
    return ""


def parse_current_wifi(key: str, assoc_text: str, ip_text: str,
                      gateway_text: str) -> dict:
    """Turn the three raw command outputs into
    ``{"ssid": str|None, "ip": str|None, "gateway": str|None}``.

    Any field that cannot be found stays ``None`` - never an exception."""
    import re
    ssid = None
    ip = None
    gateway = None
    if key == "windows":
        ssid = _parse_win_ssid(assoc_text)
        m = re.search(r"IPv4 Address[^:\n]*:\s*" + _IPV4_RE, ip_text or "")
        if m:
            ip = m.group(1)
        m = re.search(r"Default Gateway[^:\n]*:\s*" + _IPV4_RE,
                      ip_text or "")
        if m:
            gateway = m.group(1)
    else:
        ssid, _iface = parse_mac_wifi(assoc_text)
        m = re.search(_IPV4_RE, ip_text or "")
        if m:
            ip = m.group(1)
        m = re.search(r"^\s*gateway:\s*" + _IPV4_RE, gateway_text or "",
                      re.MULTILINE)
        if m:
            gateway = m.group(1)
    return {"ssid": ssid or None, "ip": ip or None,
            "gateway": gateway or None}


def detect_current_wifi(progress=None) -> dict:
    """Probe the Host PC's CURRENT Wi-Fi association (M40).

    mac: ``system_profiler SPAirPortDataType`` (SSID + associated
    interface), ``ipconfig getifaddr <iface>`` (IPv4), ``route -n get
    default`` (gateway).  Windows: ``netsh wlan show interfaces`` (SSID)
    plus one ``ipconfig`` run (IPv4 + default gateway).  Every command
    goes through :func:`run_link_cmd` (monkeypatchable in tests)."""
    key = platform_key()
    cmds = wifi_detect_cmds()
    if progress:
        progress(1, 3)
    assoc = run_link_cmd(cmds["assoc_cmd"])
    if progress:
        progress(2, 3)
    if key == "windows":
        ip_text = run_link_cmd(cmds["ip_cmd"])
        gateway_text = ""
    else:
        _ssid, iface = parse_mac_wifi(assoc)
        ip_text = (run_link_cmd(cmds["ip_cmd"].format(iface=iface))
                   if iface else "")
        gateway_text = run_link_cmd(cmds["gateway_cmd"])
    if progress:
        progress(3, 3)
    return parse_current_wifi(key, assoc, ip_text, gateway_text)


def probe_host_ap_link(gateway: str, progress=None,
                       expected_ssid: str | None = None) -> dict:
    """Orchestrate the Host PC <-> AP connection test (M31/M40).

    Runs :func:`run_link_cmd` twice - the current-association RSSI, then
    a 3-packet ping of the AP/gateway (``Connection OK`` requires >=1
    reply).  RSSI / signal-quality are always reported but do NOT gate
    the verdict by themselves; an empty gateway fails immediately.

    M40: the RSSI belongs to WHICHEVER Wi-Fi the Host PC is associated
    to - a misleading PASS is impossible when no Wi-Fi is associated
    (``no Wi-Fi associated``) or the association is not the configured
    AP (``expected_ssid`` mismatch).  The RSSI line stays visible so
    the operator sees the value that caused the mismatch.

    Returns ``{"ok": bool, "rssi": float|None, "pct": int|None,
    "lines": [...], "quality": str, "error": str}``.  `progress`, when
    given, is called as ``progress(done, total)`` at each stage."""
    import re
    cmds = wifi_link_probe_cmds()
    if progress:
        progress(1, 3)
    out = run_link_cmd(cmds["rssi_cmd"])
    current_ssid = _assoc_ssid(out)
    rssi = None
    pct = None
    lines = []
    if cmds["rssi_is_percent"]:
        m = re.search(cmds["rssi_pct_parse"], out)
        if m:
            pct = int(m.group(1))
            rssi = float(percent_to_rssi_dbm(pct))
            lines.append(f"RSSI: {rssi:.0f} dBm ({pct}%)")
        else:
            lines.append("RSSI: N/A")
    else:
        m = re.search(cmds["rssi_dbm_parse"], out)
        if m:
            rssi = float(m.group(1))
            lines.append(f"RSSI: {rssi:.0f} dBm")
        else:
            lines.append("RSSI: N/A")
    if progress:
        progress(2, 3)
    quality = signal_quality(rssi)
    expected = str(expected_ssid or "").strip()
    if not current_ssid:
        lines.append("Connection FAILED: no Wi-Fi associated")
        if progress:
            progress(3, 3)
        return {"ok": False, "rssi": rssi, "pct": pct, "lines": lines,
                "quality": quality, "error": "no Wi-Fi associated"}
    if expected and current_ssid != expected:
        lines.append(
            f'Connection FAILED: Host PC connected to "{current_ssid}", '
            f'not configured AP "{expected}"')
        if progress:
            progress(3, 3)
        return {"ok": False, "rssi": rssi, "pct": pct, "lines": lines,
                "quality": quality,
                "error": (f'Host PC connected to "{current_ssid}", not '
                          f'configured AP "{expected}"')}
    if not gateway:
        lines.append("Connection FAILED: no AP IP / gateway")
        lines.append('Configure the AP IP (gateway) or use "Auto-detect".')
        if progress:
            progress(3, 3)
        return {"ok": False, "rssi": rssi, "pct": pct, "lines": lines,
                "quality": quality, "error": "no AP IP / gateway"}
    ping_out = run_link_cmd(cmds["ping_cmd"].format(gateway))
    ok = _ping_has_reply(ping_out)
    error = "" if ok else f"no reply from {gateway}"
    lines.append("Connection OK" if ok else
                 f"Connection FAILED: {error}")
    lines.append(f"Signal Quality: {quality}")
    if progress:
        progress(3, 3)
    return {"ok": ok, "rssi": rssi, "pct": pct, "lines": lines,
            "quality": quality, "error": error}


# ---------------------------------------------------------------------------
# M196: Equipment page Wi-Fi scan / connect and Bluetooth device records.
# The UI never guesses a network or a device: it lists only what the Host
# PC reported, and a failed command is shown as a failure.
# ---------------------------------------------------------------------------
def parse_wifi_scan(text: str, key: str | None = None) -> list:
    """Return the visible SSIDs from a platform scan output.

    macOS: immediate children of ``Current Network Information:`` and
    ``Other Local Wi-Fi Networks:`` in ``system_profiler
    SPAirPortDataType``.  Windows: ``netsh wlan show networks`` lines
    ``SSID N : ...``.  Duplicates are removed; empty names are skipped.
    """
    import re
    key = key or platform_key()
    found: list = []
    if key == "windows":
        for raw in str(text or "").splitlines():
            m = re.match(r"^\s*SSID\s+\d+\s*:\s*(.+)$", raw)
            if m:
                name = m.group(1).strip()
                if name and name not in found:
                    found.append(name)
        return found
    heading_indent = None
    entry_indent = None
    headings = {"Current Network Information:",
                "Other Local Wi-Fi Networks:"}
    for raw in str(text or "").splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        indent = len(raw) - len(raw.lstrip())
        if stripped in headings:
            heading_indent = indent
            entry_indent = None
            continue
        if heading_indent is None:
            continue
        if indent <= heading_indent:
            heading_indent = None
            entry_indent = None
            continue
        if entry_indent is None:
            entry_indent = indent
        if indent == entry_indent and stripped.endswith(":"):
            name = stripped[:-1].strip()
            if name and name not in found:
                found.append(name)
    return found


def scan_nearby_wifi() -> dict:
    """Scan the SSIDs visible to the Host PC.

    Returns ``{"networks": [...], "message": str}``.  macOS uses
    ``system_profiler``; Windows uses ``netsh wlan show networks`` (the
    same built-in backend the FCT Wi-Fi step already uses).  The caller
    runs this off the UI thread because the macOS command can take
    several seconds.
    """
    key = platform_key()
    if key == "mac":
        cmd = "system_profiler SPAirPortDataType"
    elif key == "windows":
        cmd = "netsh wlan show networks"
    else:
        raise PlatformBackendMissing(
            "Wi-Fi scan: no built-in Linux host-side command")
    out = run_link_cmd(cmd, timeout_s=25)
    networks = parse_wifi_scan(out, key)
    if networks:
        return {"networks": networks,
                "message": f"Scan found {len(networks)} Wi-Fi network(s)."}
    return {"networks": [],
            "message": "Scan found no Wi-Fi network."}


def _quote_windows_arg(value: str) -> str:
    """Double-quote one argument for a ``netsh`` command line."""
    return '"' + str(value or "").replace('"', '\"') + '"'


def connect_host_wifi(ssid: str, password: str = "",
                      interface: str = "") -> tuple:
    """Ask the Host PC to join *ssid*; ``(ok, message)``.

    macOS uses ``networksetup -setairportnetwork`` and accepts the
    password.  Windows uses ``netsh wlan connect`` and therefore needs
    an existing WLAN profile; a missing profile is reported instead of
    pretending the connection worked.  This function does NOT wait for
    DHCP - the caller polls :func:`wait_for_wifi_ip`.
    """
    import shlex
    ssid = str(ssid or "").strip()
    if not ssid:
        return False, "Enter a Wi-Fi SSID first."
    key = platform_key()
    if key == "mac":
        iface = str(interface or "").strip()
        if not iface:
            rows = parse_mac_hardware_port_list(
                run_link_cmd("networksetup -listallhardwareports"))
            iface = next((row["device"] for row in rows
                          if row["kind"] == "wifi"), "en0")
        cmd = (f"networksetup -setairportnetwork {shlex.quote(iface)} "
               f"{shlex.quote(ssid)}")
        if str(password or ""):
            cmd += " " + shlex.quote(str(password))
        out = run_link_cmd(cmd, timeout_s=25)
        low = out.lower()
        if any(word in low for word in ("could not find", "not find",
                                        "error", "failed", "invalid")):
            return False, out.strip() or "The Wi-Fi join command failed."
        return True, out.strip() or f"Join request sent for {ssid}."
    if key == "windows":
        cmd = ("netsh wlan connect "
               f"name={_quote_windows_arg(ssid)} "
               f"ssid={_quote_windows_arg(ssid)}")
        out = run_link_cmd(cmd, timeout_s=25)
        low = out.lower()
        if ("completed successfully" in low or "已成功" in out
                or "connection request" in low):
            return True, out.strip()
        if "profile" in low or "配置文件" in out:
            return False, (
                "Windows has no WLAN profile for this SSID. Create it once "
                "in Windows Wi-Fi settings, then press Connect again.\n"
                + out.strip())
        return False, out.strip() or "The Wi-Fi join command failed."
    raise PlatformBackendMissing(
        "Wi-Fi connect: no built-in Linux host-side command")


def wait_for_wifi_ip(timeout_s: float = 15.0, interval_s: float = 1.0,
                    detector=None) -> dict:
    """Poll until the Host PC has a Wi-Fi IPv4, or *timeout_s* expires.

    Returns the last :func:`detect_current_wifi` result.  An empty
    result is never turned into a fabricated IP.
    """
    import time
    deadline = time.monotonic() + max(0.0, float(timeout_s))
    probe = detector or detect_current_wifi
    last: dict = {}
    while True:
        try:
            last = dict(probe() or {})
        except Exception:                    # noqa: BLE001 - best effort
            last = {}
        if is_lan_ipv4(str(last.get("ip") or "")):
            return last
        if time.monotonic() >= deadline:
            return last
        time.sleep(max(0.2, float(interval_s)))


def parse_bt_device_records(text: str) -> list:
    """Return ``[{"name", "address", "label"}]`` from a BT scan output.

    Handles ``blueutil --inquiry`` (one ``address: .., name: ..`` line
    per device), ``system_profiler SPBluetoothDataType`` (a device name
    line followed by ``Address:``), and the Windows known/paired
    friendly-name list (name only, address empty).
    """
    import re
    raw = str(text or "")
    mac_re = re.compile(r"\b([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
    records: list = []
    seen: set = set()
    current_name = None
    skip_names = {
        "bluetooth", "bluetooth controller", "not connected", "connected",
        "address", "vendor id", "product id", "firmware version",
        "minor type", "major type", "services", "paired", "configured",
        "rssi", "state", "chipset", "discoverable", "transport",
        "supported services",
    }

    def add(name: str, address: str) -> None:
        name = str(name or "").strip().strip('"')
        address = str(address or "").strip().replace("-", ":").upper()
        key = (name.lower(), address)
        if not name and not address:
            return
        if key in seen:
            return
        seen.add(key)
        label = f"{name} ({address})" if name and address else (
            name or address)
        records.append({"name": name, "address": address,
                        "label": label})

    for raw_line in raw.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        addr_m = mac_re.search(line)
        if addr_m:
            address = addr_m.group(0)
            name_m = re.search(r'name:\s*(?:"([^"]+)"|([^,]+))',
                               line, re.I)
            # The controller's own Address line is not a device.
            if re.match(r"(?i)^address\s*:", line) and not current_name \
                    and not name_m:
                continue
            name = ""
            if name_m:
                name = name_m.group(1) or name_m.group(2) or ""
            elif current_name:
                name = current_name
            add(name, address)
            current_name = None
            continue
        if line.endswith(":"):
            candidate = line[:-1].strip()
            if candidate and candidate.lower() not in skip_names:
                current_name = candidate
    if not records:
        for line in raw.splitlines():
            name = line.strip()
            if name and name.lower() not in skip_names:
                add(name, "")
    return records


def scan_host_bluetooth() -> dict:
    """List the Bluetooth devices the Host PC can see.

    macOS runs a real inquiry; Windows has no nearby scan API, so the
    result is the known / paired list and ``known_only`` is True.  The
    UI states that fact; this helper never calls the list "nearby".
    """
    key = platform_key()
    out = run_link_cmd(host_bt_scan_cmd(), timeout_s=25)
    records = parse_bt_device_records(out)
    if key == "windows":
        message = ("Windows has no nearby-device scan API; showing the "
                   "known / paired Bluetooth devices.")
    else:
        message = (f"Scan found {len(records)} Bluetooth device(s)."
                   if records else "Scan found no Bluetooth device.")
    return {"devices": records, "known_only": key == "windows",
            "message": message}


def split_bt_target(text: str) -> tuple:
    """Split a legacy ``Name (AA:BB:...)`` / address / name target."""
    import re
    raw = str(text or "").strip()
    m = re.search(r"\b([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b", raw)
    address = m.group(0).replace("-", ":").upper() if m else ""
    name = raw
    if m:
        name = (raw[:m.start()] + raw[m.end():]).strip(" ()[]-,")
        name = re.sub(r"\s{2,}", " ", name).strip()
    return name, address


# ---------------------------------------------------------------------------
# M32 Host PC Bluetooth panel: status / connected devices / scan / identity.
# ---------------------------------------------------------------------------
_WINDOWS_BT_DEVICES_CMD = (
    'powershell -NoProfile -Command "Get-PnpDevice -Class Bluetooth | '
    'Where-Object {$_.Status -eq \'OK\'} | '
    'Select-Object -ExpandProperty FriendlyName"')


_WINDOWS_BT_ADDR_CMD = (
    'powershell -NoProfile -Command "$a = Get-NetAdapter | '
    'Where-Object { $_.InterfaceDescription -like \'*Bluetooth*\' } | '
    'Select-Object -First 1; if($a){ \'BTADDR=\' + '
    '($a.MacAddress -replace \'[^0-9A-Fa-f]\',\'\') } else { \'BTADDR=\' }"')


def host_bt_status_cmd() -> str:
    """Host PC BT adapter power status command for THIS platform.

    mac: ``blueutil --raw power`` (``1``/``0``); Windows: the Bluetooth
    class device count (``> 0`` => the adapter is present/powered)."""
    key = platform_key()
    if key == "mac":
        return "blueutil --raw power"
    if key == "windows":
        return ('powershell -NoProfile -Command '
                '"@(Get-PnpDevice -Class Bluetooth).Count"')
    raise PlatformBackendMissing(
        "rf.bluetooth: no built-in Linux host-side Bluetooth CLI")


def host_bt_devices_cmd() -> str:
    """Host PC currently-connected-devices listing command."""
    key = platform_key()
    if key == "mac":
        return "system_profiler SPBluetoothDataType"
    if key == "windows":
        return _WINDOWS_BT_DEVICES_CMD
    raise PlatformBackendMissing(
        "rf.bluetooth: no built-in Linux host-side Bluetooth CLI")


def host_bt_scan_cmd() -> str:
    """Nearby-device scan command.

    mac runs a true 10 s inquiry (``blueutil --inquiry 10``).  Windows
    has no surrounding-device scan API, so the button lists the KNOWN /
    paired Bluetooth devices (immediate, no 10 s wait) - the popup says
    so explicitly (owner-approved option B, 2026-10-29)."""
    key = platform_key()
    if key == "mac":
        return "blueutil --inquiry 10"
    if key == "windows":
        return _WINDOWS_BT_DEVICES_CMD
    raise PlatformBackendMissing(
        "rf.bluetooth: no built-in Linux host-side Bluetooth CLI")


def host_bt_identity() -> tuple:
    """Best-effort Host PC Bluetooth identity ``(name, address)``.

    Returns ``("", "")`` when the backend is unavailable - the caller
    renders the pair-script command WITHOUT fabricated identity values.

    mac:     ``scutil`` ComputerName + the BD address regex'd out of
             ``system_profiler SPBluetoothDataType``.
    windows: ``$env:COMPUTERNAME`` + the LOCAL adapter's BD address via
             ``BluetoothAdapter.GetDefaultAsync().BluetoothAddress``
             (WinRT).  The 12-hex value is rendered ``AA:BB:CC:DD:EE:FF``
             to match the mac branch (same ``ToString('X12')``
             convention)."""
    import re
    key = platform_key()
    if key == "mac":
        name = (run_link_cmd(
            "scutil --get ComputerName 2>/dev/null",
            timeout_s=5) or "").strip().splitlines()
        name = name[0] if name else ""
        out = run_link_cmd("system_profiler SPBluetoothDataType",
                           timeout_s=20)
        addr = ""
        m = re.search(r"\b([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b", out)
        if m:
            addr = m.group(0).replace("-", ":")
        return name, addr
    if key == "windows":
        name = (run_link_cmd(
            'powershell -NoProfile -Command "$env:COMPUTERNAME"',
            timeout_s=10) or "").strip().splitlines()
        name = name[0] if name else ""
        addr = ""
        out = run_link_cmd(_WINDOWS_BT_ADDR_CMD, timeout_s=20)
        m = re.search(r"BTADDR=([0-9A-Fa-f]{12})", out)
        if m:
            raw = m.group(1).upper()
            addr = ":".join(raw[i:i + 2] for i in range(0, 12, 2))
        return name, addr
    return "", ""


def parse_bt_status(text: str) -> str:
    """Pure ``ON`` / ``OFF`` / ``N/A`` from the status command output.

    Both ``blueutil --raw power`` (``1``/``0``) and the PowerShell count
    share the ``int > 0`` => ON rule; anything unparseable (missing
    ``blueutil`` / backend unavailable) is ``N/A``."""
    t = (text or "").strip()
    if not t:
        return "N/A"
    first = t.splitlines()[0].strip()
    try:
        return "ON" if int(first) > 0 else "OFF"
    except ValueError:
        low = t.lower()
        if "powered" not in low and "state" not in low and "on" in low:
            return "ON"
        if low.startswith("off") or "off" in low.splitlines()[0].lower():
            return "OFF"
    return "N/A"


def parse_bt_devices(text: str) -> list:
    """Pure connected device list from the devices/scan command output.

    Returns ``"Name (aa:bb:cc:dd:ee:ff)"`` strings for mac
    (``system_profiler`` name + Address lines, and ``blueutil --inquiry``
    ``address: .., name: ..`` lines).  For Windows ``Get-PnpDevice``
    output (friendly names only, no MAC) it returns the non-empty lines
    verbatim as device names."""
    import re
    mac_re = re.compile(r"\b([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
    text = text or ""
    if not mac_re.search(text):
        # Windows friendly-name listing: no addresses at all.
        return [line.strip() for line in text.splitlines() if line.strip()]
    out: list = []
    pending_name: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        addr_m = mac_re.search(line)
        if addr_m:
            addr = addr_m.group(0).replace("-", ":").lower()
            if pending_name is None and "name" in line.lower():
                nm = re.search(r"name:\s*(.+)", line, re.I)
                pending_name = (nm.group(1).strip() if nm else "")
            out.append(f"{pending_name} ({addr})".strip()
                       if pending_name else addr)
            pending_name = None
            continue
        low = line.lower()
        if line.endswith(":"):
            name = line.rstrip(":").strip()
            if name and low[:-1] not in (
                    "address", "connected", "not connected", "minor type",
                    "services", "major type", "paired", "configured"):
                pending_name = name
    return out


def _parse_rssi_map(text: str) -> dict:
    """``name -> int RSSI`` from ``system_profiler SPBluetoothDataType``.

    Each connected/paired device block carries a ``Name:`` line then an
    ``RSSI: -57`` line; this maps them for the scan popup."""
    import re
    out: dict = {}
    current: str | None = None
    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        m = re.match(r"RSSI:\s*(-?\d+)", s)
        if m and current is not None:
            out[current] = int(m.group(1))
            current = None
            continue
        if s.endswith(":") and re.match(r"^[\w .\-()/]+:$", s):
            current = s.rstrip(":").strip()
    return out


def _rssi_for_label(label: str, rssi_map: dict):
    name = (label or "").split(" (")[0].strip()
    if name and name in rssi_map:
        return rssi_map[name]
    for k, v in rssi_map.items():
        if k and (k in name or name in k):
            return v
    return None


def format_bt_scan_result(scan_text: str, rssi_text: str,
                          dut_name: str, is_windows: bool) -> dict:
    """Render the scan popup: device lines + the DUT-hit conclusion.

    RSSI rules (owner-approved 2026-10-29):
      * Windows always ``-- dBm (Not supported by Windows 11)`` (never a
        fake number);
      * mac shows the real ``system_profiler`` dBm, else ``-- dBm``
        (device not connected => no RSSI data).

    Returns ``{"lines": [...], "verdict": str}``; ``verdict`` is empty
    when no DUT name was given."""
    lines: list = []
    if is_windows:
        lines.append("Windows has no surrounding-device scan API; showing "
                     "paired devices only.")
    devices = parse_bt_devices(scan_text)
    rssi_map = {} if is_windows else _parse_rssi_map(rssi_text)
    if devices:
        lines.append("Nearby Bluetooth devices:" if not is_windows else
                     "Known / paired Bluetooth devices:")
        for dev in devices:
            if is_windows:
                rssi_txt = "-- dBm (Not supported by Windows 11)"
            else:
                rssi = _rssi_for_label(dev, rssi_map)
                rssi_txt = f"{rssi} dBm" if rssi is not None else "-- dBm"
            lines.append(f"  {dev}  RSSI: {rssi_txt}")
    else:
        lines.append("No Bluetooth devices found.")
    verdict = ""
    if dut_name:
        found = [d for d in devices if dut_name.lower() in d.lower()]
        if found:
            if is_windows:
                verdict = (f"DUT BT name: {dut_name} 信号已找到, "
                           f"RSSI: -- dBm (Not supported by Windows 11)")
            else:
                rssi = _rssi_for_label(found[0], rssi_map)
                verdict = (f"DUT BT name: {dut_name} 信号已找到, RSSI: "
                           f"{rssi} dBm" if rssi is not None else
                           f"DUT BT name: {dut_name} 信号已找到, RSSI: "
                           f"-- dBm")
        else:
            verdict = f"DUT BT name: {dut_name} 未找到"
    return {"lines": lines, "verdict": verdict}


# ---------------------------------------------------------------------------
# M41 DUT network helpers (SSH diagnosis / Wi-Fi driver probe)
# ---------------------------------------------------------------------------
def parse_dut_ip(text: str, iface: str = "") -> str:
    """The first usable IPv4 in ``ip -4 addr show`` output (127.x /
    link-local are skipped); "" when none is present."""
    import re
    body = str(text or "")
    for candidate in re.findall(r"([0-9]+(?:\.[0-9]+){3})", body):
        if is_lan_ipv4(candidate):
            return candidate
    return ""


def wifi_driver_ready(info_text: str, iface: str = "wlan0") -> bool:
    """True when ``iw dev <iface> info`` found the wireless device (a
    missing driver / device prints "No such device" / "command not
    found")."""
    low = str(info_text or "").lower()
    if not low.strip():
        return False
    for marker in ("no such device", "not found", "cannot find",
                   "can't find", "unknown device", "no wireless"):
        if marker in low:
            return False
    return iface.lower() in low


# ---------------------------------------------------------------------------
# M41 SSH three-layer diagnosis: network -> TCP 22 -> auth
# ---------------------------------------------------------------------------
#: M77-1: packet-loss token, both dialects (Linux "0% packet loss",
#: Windows "Lost = 0 (0% loss)")
PING_LOSS_RE = r"(\d+(?:\.\d+)?)%\s*(?:packet\s*)?loss"


def ping_cmd(host: str, count: int = 1) -> str:
    """Ping command for the Host PC's platform.

    ``count`` defaults to 1 so every existing call site keeps the
    one-shot command; Windows uses ``-n``, every other host ``-c``.
    """
    try:
        count = max(1, int(count))
    except (TypeError, ValueError):
        count = 1
    key = platform_key()
    if key == "windows":
        return f"ping -n {count} {host}"
    return f"ping -c {count} {host}"


def ping_host(host: str, timeout_s: float = 4.0) -> bool:
    """True when the Host PC gets at least one ping reply from `host`."""
    if not str(host or "").strip():
        return False
    out = run_link_cmd(ping_cmd(str(host).strip()),
                       timeout_s=max(1, int(timeout_s)))
    return _ping_has_reply(out)


def tcp_port_open(host: str, port: int = 22, timeout_s: float = 4.0) -> bool:
    """True when a TCP connection to host:port succeeds (sshd reachable)."""
    import socket
    try:
        with socket.create_connection((str(host).strip(), int(port)),
                                      timeout=timeout_s):
            return True
    except Exception:                      # noqa: BLE001 - unreachable
        return False


def serial_port_devices(devices, key: str | None = None) -> list:
    """Filter ``list_ports`` device names for THIS platform.

    mac shows only ``/dev/cu.*`` (the call-out devices; ``/dev/tty.*``
    would block waiting for a carrier), Windows only ``COM*``."""
    key = key or platform_key()
    items = [str(d) for d in (devices or [])]
    if key == "mac":
        return [d for d in items if d.startswith("/dev/cu.")]
    if key == "windows":
        return [d for d in items if d.upper().startswith("COM")]
    return items


# ---------------------------------------------------------------------------
# M65: wired / wireless network module (Auto Detect, Test Connection,
# netsh Hosted Network).  Every function goes through run_link_cmd so the
# unit tests monkeypatch ONE entry point.
# ---------------------------------------------------------------------------
def parse_ipconfig(text: str) -> dict:
    """Windows ``ipconfig`` -> wired / Wi-Fi adapter IPs, port names and
    the default gateway.  Missing values stay empty (never fabricated).

    Only a real wired adapter may win ``wired_ip``: virtual switches,
    VPN/TAP clients, Bluetooth PAN and loopback adapter names are
    skipped, and a section with a gateway is preferred over one
    without."""
    import re
    result = {"wired_ip": "", "wifi_ip": "", "wired_port": "",
              "wifi_port": "", "gateway": ""}
    sections = []
    current = None
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.endswith(":") and (
                "adapter" in line.lower() or "适配器" in line):
            name = re.split(r"adapter|适配器", line, maxsplit=1,
                            flags=re.I)[-1].strip().rstrip(":")
            current = {
                "name": name,
                "wifi": bool(re.search(r"wireless|wi-fi|wlan|无线",
                                       name, re.I)),
                "ipv4": [],
                "gateway": "",
            }
            sections.append(current)
            continue
        if current is None or ":" not in line:
            continue
        label, value = line.split(":", 1)
        low = label.lower()
        if "ipv4" in low:
            found = re.search(_IPV4_RE, value)
            if found and is_lan_ipv4(found.group(1)):
                current["ipv4"].append(found.group(1))
        elif "default gateway" in low or "默认网关" in label:
            found = re.search(_IPV4_RE, value)
            if found and not current["gateway"]:
                current["gateway"] = found.group(1)

    def _pick(items):
        valid = [item for item in items
                 if item["ipv4"] and not _VIRTUAL_ADAPTER_RE.search(
                     item["name"])]
        if not valid:
            return None
        return sorted(valid, key=lambda item: 0 if item["gateway"] else 1)[0]

    wired = _pick([item for item in sections if not item["wifi"]])
    wifi = _pick([item for item in sections if item["wifi"]])
    if wired:
        result["wired_ip"] = wired["ipv4"][0]
        result["wired_port"] = wired["name"]
    if wifi:
        result["wifi_ip"] = wifi["ipv4"][0]
        result["wifi_port"] = wifi["name"]
    result["gateway"] = ((wired or {}).get("gateway")
                         or (wifi or {}).get("gateway") or "")
    return result


#: PowerShell table used by :func:`detect_host_network` on Windows.
#: One line per active IPv4 configuration:
#: ``alias|description|physical media|IPv4|gateway``.  The physical
#: media separates a real Ethernet NIC (802.3) from Wi-Fi (802.11).
_WIN_NET_TABLE_CMD = (
    'powershell -NoProfile -Command "'
    "Get-NetIPConfiguration | ForEach-Object { "
    "$_.InterfaceAlias + '|' + $_.InterfaceDescription + '|' + "
    "$_.NetAdapter.PhysicalMediaType + '|' + "
    "$_.IPv4Address.IPAddress + '|' + "
    "$_.IPv4DefaultGateway.NextHop }"
    " | Out-String -Width 4096"
    '"'
)


def parse_windows_network_table(text: str) -> dict:
    """Parse the PowerShell table emitted by ``Get-NetIPConfiguration``.

    Wired candidates must look like a physical Ethernet NIC (media
    ``802.3`` or an Ethernet / USB-LAN description).  Virtual switches,
    VPN/TAP and Bluetooth PAN are rejected by name.  A candidate with a
    default gateway wins over one without."""
    import re
    result = {"wired_ip": "", "wifi_ip": "", "wired_port": "",
              "wifi_port": "", "gateway": ""}
    wired, wifi = [], []
    for raw in str(text or "").splitlines():
        parts = [part.strip() for part in raw.split("|")]
        if len(parts) < 4:
            continue
        alias, desc, media, ip_text = parts[:4]
        gateway = parts[4] if len(parts) > 4 else ""
        found = [tok for tok in re.findall(_IPV4_RE, ip_text)
                 if is_lan_ipv4(tok)]
        if not found:
            continue
        low_media = media.lower()
        low_desc = desc.lower()
        is_wifi = ("802.11" in low_media
                   or bool(re.search(r"wi-fi|wireless|wlan|wifi",
                                     low_desc)))
        is_wired = ("802.3" in low_media
                    or bool(re.search(r"ethernet|usb.*lan|gbe|gigabit",
                                      low_desc)))
        record = {"name": alias, "ip": found[0],
                  "gateway": gateway if is_lan_ipv4(gateway) else ""}
        if is_wifi and not _VIRTUAL_ADAPTER_RE.search(alias):
            wifi.append(record)
        elif is_wired and not _VIRTUAL_ADAPTER_RE.search(alias):
            wired.append(record)

    def _pick(items):
        if not items:
            return None
        return sorted(items, key=lambda item: 0 if item["gateway"] else 1)[0]

    wired_row = _pick(wired)
    wifi_row = _pick(wifi)
    if wired_row:
        result["wired_ip"] = wired_row["ip"]
        result["wired_port"] = wired_row["name"]
    if wifi_row:
        result["wifi_ip"] = wifi_row["ip"]
        result["wifi_port"] = wifi_row["name"]
    result["gateway"] = ((wired_row or {}).get("gateway")
                         or (wifi_row or {}).get("gateway") or "")
    return result


def parse_mac_hardware_port_list(text: str) -> list:
    """``networksetup -listallhardwareports`` -> every hardware port.

    Each row is ``{"kind": "wired"|"wifi", "name": <service name>,
    "device": <enN>}``.  Keeping all rows lets Auto Detect skip an
    inactive Ethernet port and pick the one that actually has an IPv4.
    """
    import re
    rows = []
    blocks = re.split(r"\n\s*\n", str(text or ""))
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        hardware = next((ln for ln in lines
                         if ln.lower().startswith("hardware port:")), "")
        device = next((ln for ln in lines
                       if ln.lower().startswith("device:")), "")
        if not hardware or not device:
            continue
        name = hardware.split(":", 1)[1].strip()
        dev = device.split(":", 1)[1].strip()
        if re.search(r"wi-fi|airport|wireless", name, re.I):
            rows.append({"kind": "wifi", "name": name, "device": dev})
        elif re.search(r"ethernet|lan", name, re.I):
            rows.append({"kind": "wired", "name": name, "device": dev})
    return rows


def parse_mac_hardware_ports(text: str) -> dict:
    """``networksetup -listallhardwareports`` -> {"wired": dev,
    "wifi": dev} (the first device of each kind)."""
    ports: dict = {}
    for row in parse_mac_hardware_port_list(text):
        ports.setdefault(row["kind"], row["device"])
    return ports


def parse_mac_service_network(text: str) -> dict:
    """``networksetup -getinfo "<service>"`` -> IP address + Router.

    The per-service Router is the correct LAN gateway for a wired
    adapter even when the system default route points at Wi-Fi."""
    import re
    ip = re.search(r"IP address\s*:\s*" + _IPV4_RE, str(text or ""), re.I)
    router = re.search(r"Router\s*:\s*" + _IPV4_RE, str(text or ""), re.I)
    return {"ip": ip.group(1) if ip else "",
            "router": router.group(1) if router else ""}


def parse_ifconfig_addresses(text: str) -> dict:
    """``ifconfig`` -> {interface: first IPv4 address}."""
    import re
    addresses: dict = {}
    current = ""
    for raw in str(text or "").splitlines():
        if raw and not raw[0].isspace() and ":" in raw:
            current = raw.split(":", 1)[0].strip()
            continue
        found = re.search(r"inet\s+" + _IPV4_RE, raw)
        if found and current:
            addresses.setdefault(current, found.group(1))
    return addresses


def parse_mac_default_gateway(text: str) -> str:
    """``route -n get default`` -> the gateway IPv4."""
    import re
    found = re.search(r"gateway\s*:\s*" + _IPV4_RE, str(text or ""), re.I)
    return found.group(1) if found else ""


def detect_host_network() -> dict:
    """Best-effort Host PC network detection (Windows + macOS).

    Returns the same keys as :func:`parse_ipconfig`; a platform without
    the commands returns empty values (the operator fills by hand).
    Windows uses the structured ``Get-NetIPConfiguration`` table first
    and falls back to ``ipconfig``; macOS reads the hardware-port list,
    picks the Ethernet port that owns an IPv4, and asks that service
    for its Router so a Wi-Fi default route cannot supply the wired
    gateway.  Values that cannot be detected stay empty - never
    fabricated.
    M80-10: ``wifi_ssid`` is the SSID the Host PC is currently
    associated to (the Router AP of the ``router`` mode)."""
    import shlex
    key = platform_key()
    if key == "windows":
        table_text = run_link_cmd(_WIN_NET_TABLE_CMD)
        data = parse_windows_network_table(table_text)
        if not data["wired_ip"]:
            # The PowerShell table can be unavailable (older host,
            # restricted policy).  Merge the English/Chinese
            # ``ipconfig`` fallback for fields still missing.
            fallback = parse_ipconfig(run_link_cmd("ipconfig"))
            for field, value in fallback.items():
                if value and not data.get(field):
                    data[field] = value
        ssid = _parse_win_ssid(
            run_link_cmd("netsh wlan show interfaces"))
        data["wifi_ssid"] = ssid or ""
        return data
    if key == "mac":
        rows = parse_mac_hardware_port_list(
            run_link_cmd("networksetup -listallhardwareports"))
        addresses = parse_ifconfig_addresses(run_link_cmd("ifconfig"))
        wired_rows = [row for row in rows if row["kind"] == "wired"]
        wifi_rows = [row for row in rows if row["kind"] == "wifi"]
        wired_row = next(
            (row for row in wired_rows
             if is_lan_ipv4(addresses.get(row["device"], ""))), None)
        wired_ip = (addresses.get(wired_row["device"], "")
                    if wired_row else "")
        wired_gateway = ""
        if not wired_row:
            # ``ifconfig`` may miss a just-connected USB Ethernet;
            # ask each wired service directly before giving up.
            for row in wired_rows:
                info = parse_mac_service_network(run_link_cmd(
                    "networksetup -getinfo " + shlex.quote(row["name"])))
                if is_lan_ipv4(info["ip"]):
                    wired_row = row
                    wired_ip = info["ip"]
                    wired_gateway = info["router"]
                    break
        if wired_row is None and wired_rows:
            wired_row = wired_rows[0]
        if wired_row and not wired_gateway:
            info = parse_mac_service_network(run_link_cmd(
                "networksetup -getinfo " + shlex.quote(wired_row["name"])))
            if is_lan_ipv4(info["ip"]):
                wired_ip = info["ip"]
            wired_gateway = info["router"]
        wifi_row = next(
            (row for row in wifi_rows
             if is_lan_ipv4(addresses.get(row["device"], ""))), None)
        if wifi_row is None and wifi_rows:
            wifi_row = wifi_rows[0]
        wifi_ip = (addresses.get(wifi_row["device"], "")
                   if wifi_row else "")
        gateway = wired_gateway or parse_mac_default_gateway(
            run_link_cmd("route -n get default"))
        ssid, _iface = parse_mac_wifi(run_link_cmd(
            "system_profiler SPAirPortDataType", timeout_s=20))
        return {"wired_ip": wired_ip,
                "wifi_ip": wifi_ip,
                "wired_port": wired_row["device"] if wired_row else "",
                "wifi_port": wifi_row["device"] if wifi_row else "",
                "gateway": gateway, "wifi_ssid": ssid or ""}
    return {"wired_ip": "", "wifi_ip": "", "wired_port": "",
            "wifi_port": "", "gateway": "", "wifi_ssid": ""}


def parse_hostednetwork_status(text: str) -> str:
    """``netsh wlan show hostednetwork`` -> the Status value."""
    import re
    found = re.search(r"Status\s*:\s*(.+)", str(text or ""), re.I)
    return found.group(1).strip() if found else ""


def hostednetwork_status() -> str:
    """Current Hosted Network status (Windows only, "" elsewhere)."""
    if platform_key() != "windows":
        return ""
    return parse_hostednetwork_status(
        run_link_cmd("netsh wlan show hostednetwork"))


def parse_hostednetwork_supported(text: str) -> bool:
    """True when netsh reports "Hosted network supported: Yes"."""
    import re
    found = re.search(r"Hosted network supported\s*:\s*(Yes|No)",
                      str(text or ""), re.I)
    return bool(found) and found.group(1).lower() == "yes"


def hostednetwork_supported() -> bool:
    """Whether the Wi-Fi driver supports a Hosted Network (Windows)."""
    if platform_key() != "windows":
        return False
    return parse_hostednetwork_supported(
        run_link_cmd("netsh wlan show drivers"))


def hotspot_start_commands(ssid: str, key: str) -> list:
    """The netsh commands that configure + start the Hosted Network."""
    return [
        'netsh wlan set hostednetwork mode=allow ssid="%s" key="%s"'
        % (str(ssid or ""), str(key or "")),
        "netsh wlan start hostednetwork",
    ]


def hotspot_stop_command() -> str:
    """The netsh command that stops the Hosted Network."""
    return "netsh wlan stop hostednetwork"


def start_hotspot(ssid: str, key: str) -> tuple:
    """Configure + start the Windows Hosted Network; ``(ok, message)``.

    An empty key cannot start a hosted network (netsh requires 8-63
    characters) - the operator is told to enter one instead of a silent
    failure.  The empty-password YAML meaning (open hotspot on the DUT
    side) is unchanged.
    """
    ssid = str(ssid or "").strip()
    key = str(key or "").strip()
    if platform_key() != "windows":
        return False, ("Hosted Network control requires Windows netsh - "
                       "configure the hotspot on this host by hand.")
    if not ssid:
        return False, "Enter the hotspot SSID first."
    if not key:
        return False, ("Enter the hotspot password (8-63 characters): "
                       "netsh cannot start a Hosted Network without a key.")
    if not hostednetwork_supported():
        return False, ('The Wi-Fi driver reports "Hosted network supported: '
                       "No\" - use another adapter or Windows Hotspot.")
    ssid_cmd, start_cmd = hotspot_start_commands(ssid, key)
    out_set = run_link_cmd(ssid_cmd)
    out_start = run_link_cmd(start_cmd)
    low = (out_set + "\n" + out_start).lower()
    if "error" in low or "not running" in low:
        return False, ("Hotspot FAILED: " + out_start.strip()[:300]
                       + "\nCheck driver support / administrator rights.")
    return True, f'Hotspot PASSED: "{ssid}" is up (netsh Hosted Network).'


def stop_hotspot() -> tuple:
    """Stop the Windows Hosted Network; ``(ok, message)``."""
    if platform_key() != "windows":
        return False, "Hosted Network control requires Windows netsh."
    out = run_link_cmd(hotspot_stop_command())
    if "error" in out.lower():
        return False, "Hotspot FAILED: " + out.strip()[:300]
    return True, "Hotspot stopped (netsh Hosted Network)."


def test_router_gateway(gateway: str, timeout_s: int = 8) -> tuple:
    """Ping the router gateway twice; ``(ok, message)`` for modes B / 2."""
    gateway = str(gateway or "").strip()
    if not gateway:
        return False, ("No router gateway configured - run Auto Detect or "
                       "fill it in by hand.")
    mac = platform_key() != "windows"
    cmd = f"ping -c 2 {gateway}" if mac else f"ping -n 2 {gateway}"
    out = run_link_cmd(cmd, timeout_s=max(2, int(timeout_s)))
    if _ping_has_reply(out):
        return True, (f"Test Connection PASSED: the Host PC reaches the "
                      f"router gateway {gateway} (LAN / Wi-Fi link OK).")
    return False, (f"Test Connection FAILED: the router gateway {gateway} "
                   "does not answer ping - check the cable / network "
                   "settings and retry.")
