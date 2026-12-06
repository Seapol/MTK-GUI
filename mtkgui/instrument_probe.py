# -*- coding: utf-8 -*-
"""Real instrument probing for the station configuration (ID 18).

The Equipment page must never advertise an instrument that is not
actually answering.  This module is the only real probe: it enumerates
VISA resources, sends ``*IDN?`` and maps the three station roles by
their model prefix.  PyVISA is imported lazily so the GUI still starts
on a machine without a VISA runtime (every role then reports
``present: False`` with a reason).
"""
from __future__ import annotations

from typing import Callable

ROLE_MODELS = (
    ("daq973a", "DAQ973A"),
    ("u2355a", "U2355A"),
    ("n5747a", "N5747A"),
)


def _empty(reason: str) -> dict:
    return {role: {"present": False, "model": "", "serial": "",
                   "firmware": "", "reason": reason}
            for role, _prefix in ROLE_MODELS}


def probe_instruments(query: Callable[[str], str] | None = None,
                      resources: list[str] | None = None) -> dict:
    """Probe the three roles through VISA.

    Args:
        query: optional ``resource -> *IDN?`` callable (tests / an
            already-open gateway).  When omitted, PyVISA opens each
            resource itself.
        resources: optional explicit VISA resource strings.  When omitted
            every resource reported by ``ResourceManager.list_resources``
            is tried.

    Returns:
        ``{role: {present, model, serial, firmware, resource, reason}}``.
        A role is ``present`` only when its model prefix matches the
        returned identity.
    """
    result = _empty("not probed")
    identities: list[tuple[str, str]] = []

    if query is not None:
        for resource in (resources or []):
            try:
                identity = str(query(resource) or "").strip()
            except Exception as exc:        # noqa: BLE001 - probe never raises
                result["daq973a"]["reason"] = f"query failed: {exc}"
                continue
            if identity:
                identities.append((resource, identity))
    else:
        try:
            import pyvisa  # noqa: PLC0415 - optional at runtime
        except Exception as exc:            # noqa: BLE001
            for entry in result.values():
                entry["reason"] = f"PyVISA unavailable: {exc}"
            return result
        try:
            rm = pyvisa.ResourceManager()
            found = list(resources or rm.list_resources())
        except Exception as exc:            # noqa: BLE001
            for entry in result.values():
                entry["reason"] = f"VISA enumeration failed: {exc}"
            return result
        for resource in found:
            try:
                inst = rm.open_resource(resource)
                inst.timeout = 2000
                identity = str(inst.query("*IDN?") or "").strip()
                try:
                    inst.close()
                except Exception:           # noqa: BLE001
                    pass
            except Exception:               # noqa: BLE001 - try next
                continue
            if identity:
                identities.append((resource, identity))

    for role, prefix in ROLE_MODELS:
        for resource, identity in identities:
            parts = [p.strip() for p in identity.split(",")]
            model = parts[1] if len(parts) > 1 else parts[0]
            if prefix.lower() not in identity.lower():
                continue
            result[role] = {
                "present": True,
                "model": model,
                "serial": parts[2] if len(parts) > 2 else "",
                "firmware": parts[3] if len(parts) > 3 else "",
                "resource": resource,
                "reason": "",
            }
            break
        else:
            result[role]["reason"] = "no matching *IDN? reply"
    return result
