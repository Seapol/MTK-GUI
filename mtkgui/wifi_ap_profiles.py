# -*- coding: utf-8 -*-
"""Wi-Fi router AP profiles stored in ``router.groups.ap``.

The Equipment page historically kept one router AP (``ssid`` + ``password``).
Production benches often have more than one AP (for example a primary and a
backup router, or 2.4 GHz / 5 GHz SSIDs) and need to switch quickly without
losing the other credentials.

The schema keeps the legacy active fields at the top level for every existing
consumer (``router.ap.ssid`` / ``router.ap.password`` and the FCT variable
table), and adds:

``profiles``
    list of ``{"name": str, "ssid": str, "password": str}`` entries.

``active_profile``
    ``name`` of the active entry.  The top-level ``ssid`` / ``password`` are
    always kept in sync with that entry.

This module is Qt-free so the migration and merge rules can be unit-tested.
"""
from __future__ import annotations

from typing import Any


def _text(value: Any) -> str:
    return str(value if value is not None else "")


def _unique_name(base: str, used: set[str]) -> str:
    base = base.strip() or "AP"
    candidate = base
    n = 2
    while candidate in used:
        candidate = f"{base} ({n})"
        n += 1
    return candidate


def normalize_profiles(ap: Any) -> dict:
    """Return a clean ``ap`` dict with ``profiles`` and active fields synced.

    A legacy single ``ssid`` / ``password`` pair is migrated into one profile.
    Existing extra keys are preserved.
    """
    out = dict(ap) if isinstance(ap, dict) else {}
    raw = out.get("profiles")
    profiles: list[dict] = []
    used: set[str] = set()
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            ssid = _text(item.get("ssid")).strip()
            password = _text(item.get("password"))
            name = _text(item.get("name")).strip()
            if not ssid and not password:
                continue
            name = _unique_name(name or ssid or "AP", used)
            used.add(name)
            profiles.append({"name": name, "ssid": ssid,
                             "password": password})

    legacy_ssid = _text(out.get("ssid")).strip()
    legacy_password = _text(out.get("password"))
    active_name = _text(out.get("active_profile")).strip()

    chosen = next(
        (p for p in profiles if active_name and p["name"] == active_name),
        None)
    if chosen is None and not active_name and legacy_ssid:
        # Legacy single-AP payload (no profiles / no active name): carry
        # the old ssid/password into the first profile.
        chosen = next(
            (p for p in profiles
             if p["ssid"] == legacy_ssid
             and p["password"] == legacy_password),
            None)
        if chosen is None:
            name = _unique_name(legacy_ssid, used)
            used.add(name)
            chosen = {"name": name, "ssid": legacy_ssid,
                      "password": legacy_password}
            profiles.append(chosen)
    elif chosen is None and not profiles and legacy_ssid:
        name = _unique_name(active_name or legacy_ssid, used)
        used.add(name)
        chosen = {"name": name, "ssid": legacy_ssid,
                  "password": legacy_password}
        profiles.append(chosen)
    if chosen is None and profiles:
        chosen = profiles[0]

    active_name = chosen["name"] if chosen else ""
    out["profiles"] = profiles
    out["active_profile"] = active_name
    out["ssid"] = chosen["ssid"] if chosen else ""
    out["password"] = chosen["password"] if chosen else ""
    return out


def active_profile(ap: Any) -> dict:
    """Return a copy of the active profile (empty dict when none)."""
    data = normalize_profiles(ap)
    name = data.get("active_profile") or ""
    for item in data.get("profiles") or []:
        if item.get("name") == name:
            return dict(item)
    return {}


def upsert_profile(ap: Any, name: str, ssid: str, password: str,
                   make_active: bool = False) -> dict:
    """Add or update one profile; optionally make it active.

    ``name`` is a label; when blank the SSID is used.  Existing consumer
    fields stay in sync with the active profile.
    """
    data = normalize_profiles(ap)
    profiles = list(data.get("profiles") or [])
    label = _text(name).strip()
    ssid = _text(ssid).strip()
    password = _text(password)
    if not label:
        label = ssid or "AP"
    # If the caller did not pass a label, prefer updating an existing SSID
    # profile rather than creating a duplicate.
    target = None
    if not _text(name).strip() and ssid:
        target = next((p for p in profiles if p.get("ssid") == ssid), None)
    if target is None:
        target = next((p for p in profiles if p.get("name") == label), None)
    if target is None:
        used = {p.get("name") for p in profiles}
        label = _unique_name(label, used)
        profiles.append({"name": label, "ssid": ssid,
                         "password": password})
    else:
        target["ssid"] = ssid
        target["password"] = password
        label = target.get("name") or label
    data["profiles"] = profiles
    if make_active or not data.get("active_profile"):
        data["active_profile"] = label
    return normalize_profiles(data)


def remove_profile(ap: Any, name: str) -> dict:
    """Delete the profile named *name*; promote the first remaining entry."""
    data = normalize_profiles(ap)
    target = _text(name)
    remaining = [p for p in data.get("profiles") or []
                 if p.get("name") != target]
    data["profiles"] = remaining
    if data.get("active_profile") == target:
        data["active_profile"] = (remaining[0]["name"] if remaining else "")
    return normalize_profiles(data)


def set_active_profile(ap: Any, name: str) -> dict:
    """Make the named profile active; unknown names leave the data unchanged."""
    data = normalize_profiles(ap)
    wanted = _text(name)
    if any(p.get("name") == wanted for p in data.get("profiles") or []):
        data["active_profile"] = wanted
    return normalize_profiles(data)


def fill_equipment_from_host(configs: dict,
                             detected: dict | None = None,
                             overwrite: bool = False) -> list[str]:
    """Fill Host PC / Router fields from live detection.

    By default only blank fields are populated; an operator-entered value is
    never overwritten.  Pass ``overwrite=True`` for the explicit "Auto Detect
    Host" action (it refreshes the detected Host PC / Router addresses and
    current Wi-Fi SSID while keeping saved passwords and AP profiles intact).
    When the Router AP has no configured SSID/profile yet, the Host PC's
    currently associated SSID (and password when the OS provides it) becomes
    the first active profile.

    Returns a list of human-readable change labels for the status line/log.
    """
    info = dict(detected or {})
    changed: list[str] = []
    if not isinstance(configs, dict):
        return changed

    def _fill(node: dict, key: str, value: str, label: str,
              replace: bool = False) -> None:
        value = _text(value).strip()
        old = _text(node.get(key)).strip()
        if not value:
            return
        if old == value:
            return
        if not old or (overwrite and replace):
            node[key] = value
            changed.append(label)

    host_pc = configs.get("host_pc") or {}
    host_groups = host_pc.get("groups") or {}
    rj45 = host_groups.get("rj45") or {}
    wifi = host_groups.get("wifi") or {}
    bt = host_groups.get("bluetooth") or {}
    router = configs.get("router") or {}
    router_groups = router.get("groups") or {}
    ethernet = router_groups.get("ethernet") or {}

    wifi_ip = _text(info.get("wifi_ip")).strip()
    wifi_ssid = _text(info.get("wifi_ssid")).strip()
    wifi_port = _text(info.get("wifi_port")).strip()
    gateway = _text(info.get("gateway")).strip()
    wifi_password = _text(info.get("wifi_password"))

    if wifi:
        _fill(wifi, "host_ip", wifi_ip, "Host PC Wi-Fi IP", True)
        if wifi_port and _text(wifi.get("adapter")).strip() != wifi_port \
                and (overwrite or not _text(wifi.get("adapter")).strip()):
            wifi["adapter"] = wifi_port
            changed.append("Host PC Wi-Fi adapter")
        _fill(wifi, "hotspot_ssid", wifi_ssid, "Host PC Wi-Fi SSID", True)
        if wifi_password and not _text(wifi.get("hotspot_password")):
            wifi["hotspot_password"] = wifi_password
            changed.append("Host PC Wi-Fi password")
    if rj45:
        _fill(rj45, "host_ip", info.get("wired_ip"), "Host PC RJ45 IP", True)
        _fill(rj45, "lan_port", info.get("wired_port"),
              "Host PC RJ45 port", True)
        if _text(info.get("wired_ip")).strip():
            _fill(rj45, "gateway", gateway, "Host PC RJ45 gateway", True)
    if bt:
        _fill(bt, "host_name", info.get("bt_name"),
              "Host PC Bluetooth name", True)
        _fill(bt, "host_address", info.get("bt_address"),
              "Host PC Bluetooth address", True)

    if ethernet and gateway:
        _fill(ethernet, "router_ip", gateway, "Router IP", True)
        _fill(ethernet, "gateway", gateway, "Router gateway", True)

    ap_cfg = router_groups.get("ap")
    if isinstance(ap_cfg, dict):
        before = normalize_profiles(ap_cfg)
        had_ssid = _text(before.get("ssid")).strip()
        if not had_ssid and wifi_ssid:
            before["ssid"] = wifi_ssid
            before["password"] = wifi_password or ""
            before = normalize_profiles(before)
            changed.append("Router AP SSID")
            if wifi_password:
                changed.append("Router AP password")
        elif had_ssid and wifi_ssid == had_ssid and wifi_password:
            # Fill a missing password on the active profile only.
            if not _text(before.get("password")):
                before["password"] = wifi_password
                before = normalize_profiles(before)
                changed.append("Router AP password")
        if before != ap_cfg:
            ap_cfg.clear()
            ap_cfg.update(before)
            if not any(label.startswith("Router AP") for label in changed):
                changed.append("Router AP profiles")
    elif router_groups is not None and wifi_ssid:
        router_groups["ap"] = normalize_profiles(
            {"ssid": wifi_ssid, "password": wifi_password})
        changed.append("Router AP SSID")
        if wifi_password:
            changed.append("Router AP password")
    return changed