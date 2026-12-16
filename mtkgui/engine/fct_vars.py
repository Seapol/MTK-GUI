# -*- coding: utf-8 -*-
"""fct_vars — static run-local variables for FCT sequences.

The FCT sequence is authored once; values that vary by production site
(Host PC address, router AP credentials, DUT Bluetooth identity) live
once in the station / project ``equipment:`` node.  The live Test Work
Flow Console serial ports (``ser1`` ... ``ser4``) are added as runtime
values.  At run start those values are copied into a small, read-only
variable table and rendered into ``{{name}}`` placeholders in console
commands, CLI commands and transfer paths.

This module is deliberately Qt-free and side-effect free.  Dynamically
discovered DUT values (per-board MAC / Bluetooth address) are NOT part
of this table yet; they will be added by a later preflight step.

Naming rules:
* names match ``[A-Za-z_][A-Za-z0-9_]*``;
* static values never contain a newline;
* a missing static value is rendered as the empty string only when the
  source field itself is empty - callers decide whether that is an error.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

VAR_RE = re.compile(r"\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}")


@dataclass(frozen=True)
class VariableSpec:
    """One read-only variable shown in the Node 06 variable table."""

    name: str
    label: str
    source: str
    secret: bool = False


#: The public static variable surface.  Keep names stable - authoring
#: commands refer to them, so a rename is a schema change.
STATIC_VARIABLES: tuple[VariableSpec, ...] = (
    VariableSpec("host_ip", "Host PC IP",
                 "Host PC wired IP (fallback: Wi-Fi IP)"),
    VariableSpec("host_wired_ip", "Host PC wired IP",
                 "Host PC RJ45"),
    VariableSpec("host_wifi_ip", "Host PC Wi-Fi IP",
                 "Host PC Wi-Fi"),
    VariableSpec("router_ip", "Router IP", "Router Ethernet"),
    VariableSpec("ssid", "AP SSID",
                 "Router AP SSID (fallback: hotspot SSID)"),
    VariableSpec("password", "AP password",
                 "Router AP / hotspot password", secret=True),
    VariableSpec("router_ap_ssid", "Router AP SSID", "Router AP"),
    VariableSpec("router_ap_password", "Router AP password",
                 "Router AP", secret=True),
    VariableSpec("bt_name", "DUT Bluetooth name",
                 "DUT Bluetooth name"),
    VariableSpec("dut_bt_name", "DUT Bluetooth name",
                 "DUT Bluetooth name"),
    VariableSpec("dut_bt_addr", "DUT Bluetooth address",
                 "Project plan / Equipment DUT Bluetooth address"),
    VariableSpec("host_bt_name", "Host Bluetooth name",
                 "Host PC Bluetooth adapter"),
    VariableSpec("host_bt_addr", "Host Bluetooth address",
                 "Host PC Bluetooth adapter"),
    VariableSpec("dut_wifi_ssid", "DUT Wi-Fi SSID", "DUT Wi-Fi"),
    VariableSpec("dut_wifi_interface", "DUT Wi-Fi interface",
                 "DUT Wi-Fi"),
    VariableSpec("dut_ssh_ip", "DUT SSH IP", "DUT SSH"),
    VariableSpec("dut_ssh_user", "DUT SSH user", "DUT SSH"),
    VariableSpec("ser1_port", "SER1 COM port",
                 "Test Work Flow Console SER1 runtime port"),
    VariableSpec("ser2_port", "SER2 COM port",
                 "Test Work Flow Console SER2 runtime port"),
    VariableSpec("ser3_port", "SER3 COM port",
                 "Test Work Flow Console SER3 runtime port"),
    VariableSpec("ser4_port", "SER4 COM port",
                 "Test Work Flow Console SER4 runtime port"),
)

STATIC_VARIABLE_NAMES: tuple[str, ...] = tuple(
    spec.name for spec in STATIC_VARIABLES)


def _unwrap_equipment(equipment: Any) -> dict:
    """Accept the full project yaml, a station dict or the equipment node."""
    if not isinstance(equipment, dict):
        return {}
    inner = equipment.get("equipment")
    if isinstance(inner, dict):
        return inner
    station = equipment.get("station")
    if isinstance(station, dict):
        return _unwrap_equipment(station)
    return equipment


def _groups(node: Any) -> dict:
    if not isinstance(node, dict):
        return {}
    groups = node.get("groups")
    return groups if isinstance(groups, dict) else node


def _text(value: Any) -> str:
    return str(value or "").strip()


def _first(*values: Any) -> str:
    for value in values:
        text = _text(value)
        if text:
            return text
    return ""


def _cfg_value(config: Any, key: str, default: Any = "") -> Any:
    if config is None:
        return default
    if isinstance(config, dict):
        return config.get(key, default)
    return getattr(config, key, default)


def _sub_dict(node: Any, key: str) -> dict:
    if not isinstance(node, dict):
        return {}
    value = node.get(key)
    return value if isinstance(value, dict) else {}


def _serial_port(serial_ports: Any, key: str) -> str:
    """Read a serial runtime port from a ``{serN: COMx}`` mapping."""
    if not isinstance(serial_ports, dict):
        return ""
    value = serial_ports.get(key)
    if isinstance(value, dict):
        value = value.get("port") or value.get("runtime_port")
    return _text(value)


def build_static_variables(equipment: Any = None, wifi: Any = None,
                           bluetooth: Any = None, console: Any = None,
                           serial_ports: Any = None,
                           overrides: dict | None = None) -> dict[str, str]:
    """Build the static ``{{name}}`` table for one FCT run.

    ``equipment`` may be the full project yaml (with ``equipment:``),
    the station payload or the equipment node itself.  ``wifi`` /
    ``bluetooth`` are optional :class:`FctTestConfig` sub-configs; their
    explicit values win over the equipment snapshot, matching the
    historic deployment-token precedence.  ``serial_ports`` is the
    live Test Work Flow Console mapping ``{"ser1": "COM15", ...}``;
    these ports are runtime-only and never enter the project YAML.
    """
    root = _unwrap_equipment(equipment)
    host_pc = _groups(root.get("host_pc") or root.get("host") or {})
    rj45 = _groups(host_pc.get("rj45") or {})
    host_wifi = _groups(host_pc.get("wifi") or {})
    host_bt = _groups(host_pc.get("bluetooth") or {})

    router = _groups(root.get("router") or
                     _sub_dict(root.get("peripherals"), "router"))
    ap = _groups(router.get("ap") or {})
    if ap:
        try:
            from ..wifi_ap_profiles import normalize_profiles
            ap = normalize_profiles(ap)
        except Exception:                 # noqa: BLE001 - legacy payload
            pass
    ethernet = _groups(router.get("ethernet") or {})

    dut = _groups(root.get("dut") or {})
    dut_bt = _groups(dut.get("bluetooth") or {})
    dut_wifi = _groups(dut.get("wifi") or {})
    dut_ssh = _groups(dut.get("ssh") or {})
    peripherals = root.get("peripherals")
    peripherals = peripherals if isinstance(peripherals, dict) else {}

    host_wired_ip = _first(
        rj45.get("host_ip"),
        router.get("wired_host_ip"))
    host_wifi_ip = _first(
        host_wifi.get("host_ip"),
        router.get("wifi_host_ip"))
    router_ip = _first(
        ethernet.get("router_ip"),
        ethernet.get("gateway"),
        router.get("router_ip"),
        router.get("wired_gateway"),
        router.get("wifi_gateway"))

    router_ap_ssid = _first(
        ap.get("ssid"),
        router.get("router_ap_ssid"),
        router.get("hotspot_ssid"),
        host_wifi.get("hotspot_ssid"))
    router_ap_password = _first(
        ap.get("password"),
        router.get("router_ap_password"),
        router.get("hotspot_password"),
        host_wifi.get("hotspot_password"))

    dut_bt_name = _first(
        dut_bt.get("name"),
        host_bt.get("dut_name"),
        _cfg_value(bluetooth, "expected_name"))
    dut_bt_addr = _first(
        dut_bt.get("bd_addr"),
        dut_bt.get("address"),
        host_bt.get("dut_address"),
        peripherals.get("dut_mac"))

    host_bt_name = _first(
        host_bt.get("host_name"),
        host_bt.get("adapter"),
        _sub_dict(peripherals, "bluetooth").get("adapter"))
    host_bt_addr = _first(
        host_bt.get("host_address"),
        host_bt.get("host_mac"))
    if not host_bt_addr:
        # M230: the host adapter's own address is discoverable on this
        # machine; an empty Equipment field must not render `l2ping ""`.
        # Windows WinRT / macOS system_profiler answer here, and when
        # neither can the token stays unresolved so the DUT-side guard
        # reports BT_L2CAP_UNCONFIGURED instead of a fake FAIL.
        try:
            from .host_platform import host_bt_identity
            adapter_name, adapter_addr = host_bt_identity()
            host_bt_addr = adapter_addr or ""
            if not host_bt_name:
                host_bt_name = adapter_name or ""
        except Exception:                 # noqa: BLE001 - best effort
            host_bt_addr = ""
    if not host_bt_addr:
        # render_variables() substitutes in one pass, so this literal
        # survives into the command and the DUT guard can see it.
        host_bt_addr = "{{host_bt_addr}}"

    values: dict[str, str] = {
        "host_ip": _first(
            _cfg_value(wifi, "host_ip"),
            host_wired_ip,
            host_wifi_ip),
        "host_wired_ip": host_wired_ip,
        "host_wifi_ip": host_wifi_ip,
        "router_ip": router_ip,
        "ssid": _first(
            _cfg_value(wifi, "ap_ssid"),
            router_ap_ssid),
        "password": _first(
            _cfg_value(wifi, "ap_password"),
            router_ap_password),
        "router_ap_ssid": router_ap_ssid,
        "router_ap_password": router_ap_password,
        "bt_name": _first(
            _cfg_value(bluetooth, "expected_name"),
            dut_bt_name),
        "dut_bt_name": dut_bt_name,
        "dut_bt_addr": dut_bt_addr,
        "host_bt_name": host_bt_name,
        "host_bt_addr": host_bt_addr,
        "dut_wifi_ssid": _first(
            dut_wifi.get("ssid"),
            _cfg_value(wifi, "dut_ssid")),
        "dut_wifi_interface": _first(
            dut_wifi.get("interface"),
            _cfg_value(wifi, "interface")),
        "dut_ssh_ip": _first(
            dut_ssh.get("ip"),
            _cfg_value(console, "ssh_host")),
        "dut_ssh_user": _first(
            dut_ssh.get("username"),
            _cfg_value(console, "ssh_username")),
        "ser1_port": _serial_port(serial_ports, "ser1"),
        "ser2_port": _serial_port(serial_ports, "ser2"),
        "ser3_port": _serial_port(serial_ports, "ser3"),
        "ser4_port": _serial_port(serial_ports, "ser4"),
    }
    for key, value in (overrides or {}).items():
        if key in values:
            values[key] = _text(value)
    return values


def render_variables(text: str, variables: dict | None,
                    keep_unknown: bool = True) -> str:
    """Render ``{{name}}`` tokens in one pass.

    ``keep_unknown=True`` leaves an unknown token untouched, preserving
    the historic ``{{host_bt_addr}}`` fallback when the host adapter is
    unavailable.  Node 06 validation reports those tokens separately.
    """
    values = {str(k): _text(v) for k, v in (variables or {}).items()}

    def _replace(match: re.Match) -> str:
        name = match.group(1)
        if name in values:
            return values[name]
        return match.group(0) if keep_unknown else ""

    return VAR_RE.sub(_replace, str(text or ""))


def referenced_variables(text: str) -> list[str]:
    """Unique variable names referenced by ``text``, in first-use order."""
    out: list[str] = []
    for name in VAR_RE.findall(str(text or "")):
        if name not in out:
            out.append(name)
    return out


def variable_rows(variables: dict | None) -> list[tuple[str, str, str, bool]]:
    """``(name, value, source, secret)`` rows for the read-only UI."""
    values = variables or {}
    rows: list[tuple[str, str, str, bool]] = []
    for spec in STATIC_VARIABLES:
        value = _text(values.get(spec.name))
        rows.append((spec.name, value, spec.source, spec.secret))
    return rows


#: The names the Node 06 validator accepts out of the box.  Dynamic
#: capture variables are intentionally absent until the preflight step
#: exists.
KNOWN_STATIC_VARIABLES: frozenset[str] = frozenset(STATIC_VARIABLE_NAMES)

#: Runtime-only tokens owned by the executor (not static Equipment fields).
RUNTIME_VARIABLES: frozenset[str] = frozenset({"dut_report"})
