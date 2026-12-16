# -*- coding: utf-8 -*-
"""M186: the station equipment configuration file (Qt-free).

``Station_Equipment_config.yaml`` lives in the writable config dir (M191;
a one-time copy from the legacy work folder) and is the single source of
truth for the station hardware: instrument identities, resources, fixture type,
peripheral presence and console channel names + connection parameters.

The project YAML keeps only an import snapshot; serial COM ports and
SSH credentials stay runtime-only / keyring-backed.  This module only
ever reads/writes the station file - it never writes a project YAML.
"""
from __future__ import annotations

import os
import re
import shutil
import socket
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import yaml

from .equipment_sections import normalize as _normalize_sections
from .equipment_sections import summarize as _summarize_sections
from .functions import station_functions
from mtkgui import app_paths

#: the fixed file name under ``app_paths.config_dir()``
STATION_FILE_NAME = "Station_Equipment_config.yaml"
SCHEMA_VERSION = 1

#: the three instrument roles reported in ``capabilities.instruments``
INSTRUMENT_ROLES = ("daq973a", "u2355a", "n5747a")

#: station equipment key each instrument role maps onto
_ROLE_EQUIPMENT_KEY = {
    "daq973a": "daq973a",
    "u2355a": "u2355a",
    "n5747a": "psu",
}


class StationConfigError(ValueError):
    """The station file is missing, malformed or failed validation."""


@dataclass(frozen=True)
class StationIssue:
    """One station-compatibility finding (never raised, only reported)."""

    severity: str    # "warn" | "error"
    code: str
    message: str


# ---------------------------------------------------------------------------
# path
# ---------------------------------------------------------------------------
def station_path() -> Path:
    """The station file path: ``config_dir()/Station_Equipment_config.yaml``."""
    return app_paths.config_dir() / STATION_FILE_NAME


def legacy_station_path() -> Path:
    """The pre-M191 location under the legacy work dir."""
    return app_paths.work_dir() / STATION_FILE_NAME


def migrate_legacy_station() -> Path | None:
    """Copy the legacy work station file once. Never delete the old file.

    Returns the new path after a copy; ``None`` when the new file already
    exists, the old file is missing, or the copy failed.
    """
    new = station_path()
    if new.exists():
        return None
    old = legacy_station_path()
    if not old.is_file():
        return None
    try:
        new.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(old, new)
        return new
    except OSError:
        return None


# ---------------------------------------------------------------------------
# optional sections
# ---------------------------------------------------------------------------
def station_sharepoint(data: dict) -> dict:
    """The optional ``sharepoint:`` section ({} when absent or malformed).

    M254c: the station file owns the SharePoint CONNECTION (site, token,
    mode, period, browser-session cookies); the folder to upload belongs
    to the project YAML (see :mod:`mtkgui.project_sharepoint`).  A station
    file without the section stays legal.
    """
    section = (data or {}).get("sharepoint")
    return dict(section) if isinstance(section, dict) else {}


def set_station_sharepoint(data: dict, section: dict) -> dict:
    """Replace the station's ``sharepoint:`` section in place."""
    data["sharepoint"] = dict(section or {})
    return data


# ---------------------------------------------------------------------------
# default / derive
# ---------------------------------------------------------------------------
def default_station(equipment: dict, console_channels: list[dict],
                    fixture_type: str, station_id: str | None = None,
                    host: str | None = None) -> dict:
    """The full station file dict for a fresh template.

    ``saved_at`` / ``revision`` are filled by :func:`save_station`.
    """
    host = host or socket.gethostname()
    station_id = station_id or f"STN-{host}"
    channels = list(console_channels) if console_channels else [
        {"name": "SER1", "kind": "serial", "params": {}}]
    return {
        "schema_version": SCHEMA_VERSION,
        "station": {
            "id": station_id,
            "host": host,
            "saved_at": "",
            "revision": 0,
        },
        "equipment": _normalize_sections(equipment),
        "sections": _summarize_sections(_normalize_sections(equipment)),
        "console": channels,
        "capabilities": derive_capabilities(
            equipment, channels, fixture_type),
    }


def _instrument_snapshot(entry) -> dict:
    """One instrument role -> ``capabilities.instruments`` snapshot."""
    if not isinstance(entry, dict) or not entry:
        return {"present": False, "model": "", "serial": "",
                "firmware": "", "interface": "", "address": ""}
    conn = entry.get("connection") or {}
    identified = entry.get("identified") or {}
    return {
        "present": True,
        "model": str(identified.get("model") or ""),
        "serial": str(identified.get("serial") or ""),
        "firmware": str(identified.get("firmware") or ""),
        "interface": str(conn.get("interface") or ""),
        "address": str(conn.get("address") or ""),
    }


def _derive_resources(equipment: dict) -> dict:
    """Resource counts derived from the equipment keys present."""
    m908a_1 = 40 if equipment.get("m908a_1") else 0
    m908a_2 = 40 if equipment.get("m908a_2") else 0
    has_u2355a = bool(equipment.get("u2355a"))
    has_m907a = bool(equipment.get("m907a"))
    return {
        "r_gnd_points": m908a_1 + m908a_2,
        "voltage_points": m908a_1 + m908a_2,
        "rails": 12 if has_u2355a else 0,
        "counters": 2 if has_u2355a else 0,
        "dio_lines": 24 if has_u2355a else 0,
        "ai_channels": 12 if has_u2355a else 0,
        "fixture_signals": 8 if has_m907a else 0,
    }


def _derive_fixture(equipment: dict, fixture_type: str) -> dict:
    """Fixture capability block (probe pins + control signals)."""
    control_board = equipment.get("control_board") or {}
    groups = control_board.get("groups") or {}
    signals = groups.get("signals") or {}
    return {
        "type": fixture_type,
        "probe_pins": 80,
        "control_signals": len(signals) if signals else 8,
    }


def _derive_peripherals(equipment: dict) -> dict:
    """Flat ``group.item -> bool`` presence map (FV-16 / FV-67)."""
    host_pc = (equipment.get("host_pc") or {}).get("groups") or {}
    router = (equipment.get("router") or {}).get("groups") or {}
    return {
        "console.serial": bool(host_pc.get("serial")),
        "console.ssh_ethernet": bool(host_pc.get("ssh")),
        "console.ssh_wifi": False,
        "networking.ethernet": bool(host_pc.get("rj45")),
        "networking.wifi": bool(host_pc.get("wifi")),
        "networking.bluetooth": bool(host_pc.get("bluetooth")),
        "networking.router": bool((router.get("enabled") or {}).get("enabled")),
    }


def host_identity(station: dict) -> dict:
    """Read-only Host PC / DUT identity fields for Node 04.

    The station is the single source for ``host_ip`` / ``host_bt_mac`` /
    ``dut_target``.  Node 04 only mirrors them; the DUT MAC stays a
    project plan value and is therefore not returned here.
    """
    equipment = (station or {}).get("equipment") or {}
    host_pc = equipment.get("host_pc") or {}
    groups = host_pc.get("groups") or host_pc
    rj45 = groups.get("rj45") or {}
    wifi = groups.get("wifi") or {}
    bt = groups.get("bluetooth") or {}
    host_ip = str(rj45.get("host_ip") or wifi.get("host_ip") or "").strip()
    host_bt_name = str(bt.get("host_name") or bt.get("adapter") or "").strip()
    host_bt_mac = str(bt.get("host_address") or "").strip().upper()
    dut_name = str(bt.get("dut_name") or "").strip()
    dut_address = str(bt.get("dut_address") or "").strip().upper()
    if not dut_name and not dut_address:
        legacy = str(bt.get("scan_targets") or "").strip()
        if legacy:
            dut_name, _sep, rest = legacy.partition(" (")
            dut_address = rest.rstrip(")").strip().upper()
    target_parts = []
    if dut_name:
        target_parts.append(dut_name)
    if dut_address:
        target_parts.append(f"({dut_address})" if dut_name else dut_address)
    return {
        "host_ip": host_ip,
        "host_bt_name": host_bt_name,
        "host_bt_mac": host_bt_mac,
        "dut_target": " ".join(target_parts).strip(),
        "dut_name": dut_name,
        "dut_address": dut_address,
    }


def derive_capabilities(equipment: dict, console_channels: list[dict],
                        fixture_type: str) -> dict:
    """Recompute the human-readable capability snapshot.

    This is never the write source - it is rebuilt from ``equipment`` +
    ``console`` + ``fixture_type`` on every save / load.
    """
    return {
        "instruments": {
            role: _instrument_snapshot(equipment.get(_ROLE_EQUIPMENT_KEY[role]))
            for role in INSTRUMENT_ROLES
        },
        "resources": _derive_resources(equipment),
        "fixture": _derive_fixture(equipment, fixture_type),
        "console": [str(ch.get("name") or "") for ch in console_channels],
        "peripherals": _derive_peripherals(equipment),
        "functions": station_functions(equipment, console_channels),
    }


# ---------------------------------------------------------------------------
# load / save
# ---------------------------------------------------------------------------
def _read_revision(path: Path) -> int | None:
    """The stored revision, or None when the file is absent / unreadable."""
    try:
        if not path.is_file():
            return None
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return int((data.get("station") or {}).get("revision") or 0)
    except Exception:                 # noqa: BLE001 - a bad file -> start at 1
        return None


def _strip_serial_ports(data: dict) -> bool:
    """Remove legacy serial ``port`` keys from the station file.

    A COM port is runtime-only (selected in Test Work Flow > Console);
    it must never be persisted.  Returns True when anything was removed.
    """
    changed = False
    for entry in (data.get("console") or []):
        if not isinstance(entry, dict) or entry.get("kind") != "serial":
            continue
        params = entry.get("params")
        if isinstance(params, dict) and "port" in params:
            params.pop("port", None)
            changed = True
    return changed


def load_station(path: str | Path | None = None) -> dict:
    """Load + validate the station file; recompute ``capabilities``.

    Raises:
        FileNotFoundError: the file does not exist (caller builds the
            template).
        StationConfigError: malformed YAML, wrong schema version, or a
            missing required field.
    """
    p = Path(path) if path is not None else station_path()
    if not p.is_file():
        raise FileNotFoundError(str(p))
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise StationConfigError(
            f"station config is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise StationConfigError("station config must be a mapping")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise StationConfigError("schema_version must be 1")
    station = data.get("station") or {}
    if not station.get("id"):
        raise StationConfigError("station.id is required")
    if not station.get("host"):
        raise StationConfigError("station.host is required")
    equipment = data.get("equipment")
    if not isinstance(equipment, dict) or not equipment:
        raise StationConfigError(
            "equipment must be a mapping with at least one entry")
    console = data.get("console") or []
    names = [str(ch.get("name") or "") for ch in console
             if isinstance(ch, dict)]
    if len(names) != len(set(names)):
        raise StationConfigError("console channel names must be unique")

    _strip_serial_ports(data)
    data["equipment"] = _normalize_sections(data.get("equipment") or {})
    data["sections"] = _summarize_sections(data["equipment"])

    stored = data.get("capabilities") or {}
    fixture_type = str((stored.get("fixture") or {}).get("type") or "")
    recomputed = derive_capabilities(
        equipment, data.get("console") or [], fixture_type)
    if stored != recomputed:
        data["_capabilities_stale"] = True
    data["capabilities"] = recomputed
    errors = validate_station(data)
    if errors:
        raise StationConfigError(errors[0])
    return data


def save_station(data: dict, path: str | Path | None = None) -> Path:
    """Validate, stamp, refresh capabilities and atomically write.

    Raises:
        StationConfigError: the data failed :func:`validate_station`.
    """
    errors = validate_station(data)
    if errors:
        raise StationConfigError(errors[0])
    _strip_serial_ports(data)
    data["equipment"] = _normalize_sections(data.get("equipment") or {})
    data["sections"] = _summarize_sections(data["equipment"])
    p = Path(path) if path is not None else station_path()
    p.parent.mkdir(parents=True, exist_ok=True)

    station = data.setdefault("station", {})
    station["saved_at"] = datetime.now().astimezone().isoformat(
        timespec="seconds")
    previous = _read_revision(p)
    station["revision"] = (previous + 1) if previous is not None else 1

    fixture = (data.get("capabilities") or {}).get("fixture") or {}
    fixture_type = str(fixture.get("type") or "")
    data["capabilities"] = derive_capabilities(
        data.get("equipment") or {}, data.get("console") or [],
        fixture_type)

    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
        encoding="utf-8")
    os.replace(tmp, p)
    return p


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------
def validate_station(data: dict) -> list[str]:
    """Human-readable errors; ``[]`` when valid."""
    errors: list[str] = []
    if data.get("schema_version") != SCHEMA_VERSION:
        errors.append("schema_version must be 1")
    station = data.get("station") or {}
    if not station.get("id"):
        errors.append("station.id is required")
    if not station.get("host"):
        errors.append("station.host is required")
    equipment = data.get("equipment")
    if not isinstance(equipment, dict) or not equipment:
        errors.append("equipment must be a mapping with at least one entry")

    console = data.get("console") or []
    names = [str(ch.get("name") or "") for ch in console
             if isinstance(ch, dict)]
    if len(names) != len(set(names)):
        errors.append("console channel names must be unique")
    serial = sum(1 for ch in console if ch.get("kind") == "serial")
    ssh = sum(1 for ch in console if ch.get("kind") == "ssh")
    if serial > 4:
        errors.append("serial console supports at most SER1..SER4")
    if ssh > 1:
        errors.append("SSH supports at most SSH1")

    caps = data.get("capabilities") or {}
    instruments = caps.get("instruments") or {}
    for role in instruments:
        if role not in INSTRUMENT_ROLES:
            errors.append(
                "capabilities.instruments may contain only "
                "daq973a, u2355a, n5747a")
    resources = caps.get("resources") or {}
    for value in resources.values():
        if not isinstance(value, int) or isinstance(value, bool) \
                or value < 0:
            errors.append(
                "capabilities.resources values must be non-negative "
                "integers")
    return errors


# ---------------------------------------------------------------------------
# accessors
# ---------------------------------------------------------------------------
def station_fixture_type(data: dict) -> str:
    """The station's fixture type (``capabilities.fixture.type``)."""
    caps = data.get("capabilities") or {}
    return str((caps.get("fixture") or {}).get("type") or "")


def station_channel_names(data: dict) -> list[str]:
    """Console channel names in file order."""
    return [str(ch.get("name") or "") for ch in (data.get("console") or [])
            if ch.get("name")]


def station_channel_params(data: dict, name: str) -> dict | None:
    """The params of one channel by name, or None when absent."""
    for ch in (data.get("console") or []):
        if ch.get("name") == name:
            return dict(ch.get("params") or {})
    return None


def station_channels(data: dict) -> list[dict]:
    """The station console channels (name + kind + params) in file order.

    Each entry already carries the full channel shape (``name``,
    ``kind``, ``params``) - the same shape ``apply_station_channels``
    and ``apply_yaml_channels`` consume.
    """
    return [dict(ch) for ch in (data.get("console") or [])
            if isinstance(ch, dict)]


_FALSE_WORDS = {"", "0", "false", "no", "off", "none", "disabled"}


def _truthy(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() not in _FALSE_WORDS


def _as_int(value, default):
    """Tolerant int for hand-edited station fields."""
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def console_groups_from_station(data: dict) -> dict:
    """Legacy station ``console`` section -> Equipment dialog groups.

    Old station files keep their serial / SSH parameters in a separate
    ``console`` list, while the Equipment page keeps them under
    ``host_pc.groups.serial`` / ``host_pc.groups.ssh``.  The startup
    migration seeds the Equipment groups from that list so the first
    Console Config edit cannot silently blank a port that only existed
    in the legacy section.
    """
    serial: dict = {}
    ssh: dict = {}
    for entry in station_channels(data):
        name = str(entry.get("name") or "")
        params = dict(entry.get("params") or {})
        if name.upper().startswith("SER"):
            serial[name.lower()] = {
                "baud": str(params.get("baudrate")
                            or params.get("baud") or ""),
                "data": str(params.get("bytesize_key")
                            or params.get("data") or ""),
                "parity": str(params.get("parity_key")
                              or params.get("parity") or ""),
                "stop": str(params.get("stopbits_key")
                            or params.get("stop") or ""),
                "flow": ("1" if _truthy(
                    params.get("flow_control")
                    if params.get("flow_control") is not None
                    else params.get("flow")) else ""),
            }
        elif name.upper() == "SSH1":
            ssh["ssh1"] = {
                "host": str(params.get("host") or ""),
                "port": str(params.get("port") or ""),
                "user": str(params.get("username")
                            or params.get("user") or ""),
                "credential_ref": str(
                    params.get("credential_ref") or "station_ssh_ssh1"),
            }
    return {"serial": serial, "ssh": ssh}


def console_channels_from_equipment(equipment: dict, fallback=None) -> list[dict]:
    """The five fixed station channels from the Equipment page groups.

    Equipment > Host PC > Console Config is the single configuration
    source for SER1-SER4 + SSH1.  The returned entries always contain
    all five names; an empty port/host simply leaves that tab
    unconfigured until the operator fills it in.

    Field names differ between the Equipment group dialogs
    (``baud`` / ``data`` / ``parity`` / ``stop`` / ``flow``) and the
    serial worker (``baudrate`` / ``bytesize_key`` / ...), so this
    adapter is the one place that translates them.
    """
    host = (equipment or {}).get("host_pc") or {}
    # Accept both shapes: the live Equipment page keeps channels under
    # ``host_pc.groups.serial`` while the station YAML flattens them to
    # ``host_pc.serial``.  A mismatch here silently dropped every port
    # and left the console tabs unconfigured (F1/F4).
    groups = host.get("groups") or host
    serials = groups.get("serial") or {}
    ssh_group = groups.get("ssh") or {}
    ssh = (ssh_group.get("ssh1") or {}) if isinstance(ssh_group, dict) else {}
    old = {str(ch.get("name") or ""): ch for ch in (fallback or [])
           if isinstance(ch, dict)}

    def _fallback_params(name):
        entry = old.get(name) or {}
        base = dict(entry.get("params") or {})
        return base

    channels: list[dict] = []
    for n in range(1, 5):
        raw = serials.get(f"ser{n}") or {}
        params = {
            "baudrate": _as_int(raw.get("baud"), 115200),
            "bytesize_key": str(raw.get("data") or "8"),
            "parity_key": str(raw.get("parity") or "None"),
            "stopbits_key": str(raw.get("stop") or "1"),
            "flow_control": _truthy(raw.get("flow")),
        }
        channels.append({"name": f"SER{n}", "kind": "serial",
                         "params": params})

    params = {
        "host": str(ssh.get("host") or ""),
        "port": _as_int(ssh.get("port"), 22),
        "username": str(ssh.get("user") or ""),
        "credential_ref": str(
            ssh.get("credential_ref") or "station_ssh_ssh1"),
    }
    if not params["host"]:
        legacy = _fallback_params("SSH1")
        if legacy.get("host"):
            params = {**params, **legacy}
    channels.append({"name": "SSH1", "kind": "ssh", "params": params})
    return channels


def station_instrument(data: dict, role: str) -> dict | None:
    """One instrument role snapshot from ``capabilities.instruments``."""
    caps = data.get("capabilities") or {}
    instruments = caps.get("instruments") or {}
    return instruments.get(role)


# ---------------------------------------------------------------------------
# identify
# ---------------------------------------------------------------------------
def parse_idn(reply: str) -> dict:
    """Split a raw ``*IDN?`` reply into model / serial / firmware.

    A 3-part reply leaves ``firmware`` empty; surrounding whitespace is
    stripped.
    """
    parts = [str(p).strip() for p in str(reply or "").split(",")]
    return {
        "model": parts[1] if len(parts) > 1 else "",
        "serial": parts[2] if len(parts) > 2 else "",
        "firmware": parts[3] if len(parts) > 3 else "",
    }


def identify_instruments(query_fn: Callable[[str], str]) -> dict:
    """Query the three roles in order via ``query_fn``.

    ``query_fn(role)`` returns the raw ``*IDN?`` string.  A role that
    raises becomes ``{"present": False, "error": ...}`` and the remaining
    roles are still queried.
    """
    result: dict = {}
    for role in INSTRUMENT_ROLES:
        try:
            parsed = parse_idn(query_fn(role))
            result[role] = {"present": True, **parsed}
        except Exception as exc:      # noqa: BLE001 - one role never stops the sweep
            result[role] = {"present": False, "error": str(exc)}
    return result


# ---------------------------------------------------------------------------
# plan compatibility
# ---------------------------------------------------------------------------
def _get(obj, name: str, default=None):
    """Read one field from a dataclass OR a plain dict (duck-typed)."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _plan_rows(plan, name: str) -> list:
    rows = _get(plan, name, None)
    return list(rows) if rows else []


def _plan_rails_rows(plan) -> list:
    rails = _get(plan, "rails", None)
    if rails is None:
        return []
    rows = _get(rails, "rows", None)
    return list(rows) if rows else []


def _plan_source(plan) -> str:
    return str(_get(plan, "source", "") or "")


def _plan_fixture_type(plan) -> str:
    fixture = _get(plan, "fixture", None)
    if fixture is None:
        return ""
    return str(_get(fixture, "type", "") or "")


def _plan_peripheral_flags(plan) -> dict:
    periph = _get(plan, "peripherals", None)
    if periph is None:
        return {}
    return {
        "wifi": bool(_get(periph, "wifi", False)),
        "bt": bool(_get(periph, "bt", False)),
        "router": bool(_get(periph, "router", False)),
    }


def _present(instruments: dict, role: str) -> bool:
    entry = instruments.get(role) or {}
    return bool(entry.get("present"))


def check_plan(plan_equipment, console_names: list[str],
               station: dict) -> list[StationIssue]:
    """Diff a plan against the station; deterministic, never raises."""
    issues: list[StationIssue] = []

    power_rows = _plan_rows(plan_equipment, "power_rows")
    clock_rows = _plan_rows(plan_equipment, "clock_rows")
    rails_rows = _plan_rails_rows(plan_equipment)
    ict_required = bool(power_rows or clock_rows or rails_rows)

    caps = station.get("capabilities") or {}
    instruments = caps.get("instruments") or {}
    resources = caps.get("resources") or {}
    fixture_cap = caps.get("fixture") or {}
    peripherals_cap = caps.get("peripherals") or {}

    if ict_required:
        if not _present(instruments, "daq973a"):
            issues.append(StationIssue(
                "error", "instrument.missing.daq973a",
                "the DAQ973A mainframe is not present on this station"))
        if rails_rows and not _present(instruments, "u2355a"):
            issues.append(StationIssue(
                "error", "instrument.missing.u2355a",
                "the U2355A is not present but the plan carries rails"))
        if _plan_source(plan_equipment) == "psu" \
                and not _present(instruments, "n5747a"):
            issues.append(StationIssue(
                "error", "instrument.missing.n5747a",
                "the N5747A PSU is not present but the plan uses a PSU"))

        if len(power_rows) > int(resources.get("r_gnd_points", 0)):
            issues.append(StationIssue(
                "error", "resource.short.r_gnd_points",
                f"{len(power_rows)} power nets need more R-GND points"))
        if len(power_rows) > int(resources.get("voltage_points", 0)):
            issues.append(StationIssue(
                "error", "resource.short.voltage_points",
                f"{len(power_rows)} power nets need more voltage points"))
        if len(rails_rows) > int(resources.get("rails", 0)):
            issues.append(StationIssue(
                "error", "resource.short.rails",
                f"{len(rails_rows)} rails need more rail channels"))

    plan_fixture = _plan_fixture_type(plan_equipment)
    station_fixture = str(fixture_cap.get("type") or "")
    if plan_fixture and station_fixture \
            and plan_fixture.lower() != station_fixture.lower():
        issues.append(StationIssue(
            "error", "fixture.type.mismatch",
            f"plan fixture {plan_fixture} != station {station_fixture}"))

    periph_map = {
        "wifi": "networking.wifi",
        "bt": "networking.bluetooth",
        "router": "networking.router",
    }
    for flag, station_key in periph_map.items():
        if _plan_peripheral_flags(plan_equipment).get(flag) \
                and not peripherals_cap.get(station_key):
            issues.append(StationIssue(
                "error", f"peripheral.missing.{station_key}",
                f"the plan needs {station_key} but the station lacks it"))

    station_names = set(station_channel_names(station))
    for name in console_names:
        if name not in station_names:
            issues.append(StationIssue(
                "warn", f"console.missing.{name}",
                f"console channel {name} is not defined on this station"))

    issues.sort(key=lambda i: (0 if i.severity == "error" else 1, i.code))
    return issues
