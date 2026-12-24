# -*- coding: utf-8 -*-
"""Background SharePoint session check state machine and daemon.

Lamp semantics (user direction 2026-12-24):

* grey   — launch state, first check not run yet
* yellow — check failed, retry randomized between ``random_min_min`` and
           ``random_max_min`` minutes
* green  — check succeeded (or manual Upload / Test Connection succeeded)
* red    — ``red_after`` consecutive failures; automatic probing STOPS.
           A manual Sync / Pack & Upload / Test Connection success turns
           the lamp green again and resumes the background schedule.

Only this state file is written; no credentials or report content.
"""
from __future__ import annotations

import json
import random
import threading
import time
from datetime import datetime
from pathlib import Path

from mtkgui import app_paths

STATE_GREY = "grey"
STATE_YELLOW = "yellow"
STATE_GREEN = "green"
STATE_RED = "red"
STATES = (STATE_GREY, STATE_YELLOW, STATE_GREEN, STATE_RED)
STATE_NAME = "session_check.json"


def state_path(state_dir=None) -> Path:
    root = (Path(state_dir).expanduser() if state_dir
            else app_paths.work_dir() / "sharepoint_state")
    return root / STATE_NAME


def default_state() -> dict:
    return {
        "state": STATE_GREY,
        "failures": 0,
        "last_check_ts": 0.0,
        "last_ok_ts": 0.0,
        "last_error": "",
        "next_probe_ts": 0.0,
    }


def load_state(state_dir=None) -> dict:
    state = default_state()
    try:
        data = json.loads(state_path(state_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return state
    if not isinstance(data, dict):
        return state
    for key in state:
        if key in data:
            state[key] = data[key]
    if state["state"] not in STATES:
        state["state"] = STATE_GREY
    try:
        state["failures"] = max(0, int(state["failures"]))
    except (TypeError, ValueError):
        state["failures"] = 0
    for key in ("last_check_ts", "last_ok_ts", "next_probe_ts"):
        try:
            state[key] = float(state[key] or 0.0)
        except (TypeError, ValueError):
            state[key] = 0.0
    state["last_error"] = str(state.get("last_error") or "")
    return state


def save_state(state: dict, state_dir=None) -> Path:
    target = state_path(state_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    payload = dict(default_state())
    payload.update(state or {})
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    tmp.replace(target)
    return target


class SessionCheckMachine:
    """Pure state transitions with injectable clock/random source."""

    def __init__(self, config: dict | None = None, state: dict | None = None,
                 *, now=None, rand=None):
        self.config = self._clean_config(config)
        self.state = dict(default_state())
        self.state.update(state or {})
        self._now = now if now is not None else time.time
        self._rand = rand or random.uniform

    @staticmethod
    def _clean_config(config: dict | None) -> dict:
        cfg = {
            "enabled": True,
            "first_check_min": 15,
            "random_min_min": 10,
            "random_max_min": 15,
            "red_after": 3,
        }
        cfg.update({k: v for k, v in dict(config or {}).items() if k in cfg})
        cfg["enabled"] = bool(cfg["enabled"])
        for key in ("first_check_min", "random_min_min", "random_max_min",
                    "red_after"):
            try:
                cfg[key] = int(cfg[key])
            except (TypeError, ValueError):
                cfg[key] = 3 if key == "red_after" else 15
        cfg["first_check_min"] = max(1, min(1440, cfg["first_check_min"]))
        cfg["random_min_min"] = max(1, min(1440, cfg["random_min_min"]))
        cfg["random_max_min"] = max(cfg["random_min_min"],
                                    min(1440, cfg["random_max_min"]))
        cfg["red_after"] = max(1, min(10, cfg["red_after"]))
        return cfg

    # ------------------------------------------------------- scheduling
    def _now_ts(self, now=None) -> float:
        if now is not None:
            return float(now)
        value = self._now() if callable(self._now) else self._now
        if isinstance(value, datetime):
            return value.timestamp()
        return float(value)

    def _retry_delay_s(self) -> float:
        low = float(self.config["random_min_min"])
        high = float(self.config["random_max_min"])
        high = max(low, high)
        return self._rand(low, high) * 60.0

    def arm(self, now=None) -> None:
        """Schedule the first probe when none is armed yet."""
        cfg = self.config
        if not cfg["enabled"]:
            self.state["next_probe_ts"] = 0.0
            return
        if self.state["state"] == STATE_RED:
            self.state["next_probe_ts"] = 0.0
            return
        if float(self.state.get("next_probe_ts") or 0.0) > 0.0:
            return
        at = self._now_ts(now)
        delay = (cfg["first_check_min"] * 60.0
                 if self.state["state"] == STATE_GREY
                 else self._retry_delay_s())
        self.state["next_probe_ts"] = at + delay

    def apply_config(self, config: dict, now=None) -> None:
        """Save-triggered reload: enabled/disabled takes effect now."""
        self.config = self._clean_config(config)
        at = self._now_ts(now)
        if not self.config["enabled"] or self.state["state"] == STATE_RED:
            self.state["next_probe_ts"] = 0.0
        elif float(self.state.get("next_probe_ts") or 0.0) <= 0.0:
            self.state["next_probe_ts"] = (
                at + self.config["first_check_min"] * 60.0)

    def due(self, now=None) -> bool:
        if not self.config["enabled"] or self.state["state"] == STATE_RED:
            return False
        next_ts = float(self.state.get("next_probe_ts") or 0.0)
        return next_ts > 0.0 and self._now_ts(now) >= next_ts

    # -------------------------------------------------------- outcomes
    def record_success(self, now=None, *, manual: bool = False) -> dict:
        at = self._now_ts(now)
        self.state["state"] = STATE_GREEN
        self.state["failures"] = 0
        self.state["last_check_ts"] = at
        self.state["last_ok_ts"] = at
        self.state["last_error"] = ""
        if self.config["enabled"]:
            self.state["next_probe_ts"] = at + self._retry_delay_s()
        else:
            self.state["next_probe_ts"] = 0.0
        return self.snapshot()

    def record_failure(self, now=None, error: str = "") -> dict:
        at = self._now_ts(now)
        failures = int(self.state.get("failures") or 0) + 1
        self.state["failures"] = failures
        self.state["last_check_ts"] = at
        self.state["last_error"] = str(error or "session check failed")
        if failures >= int(self.config["red_after"]):
            self.state["state"] = STATE_RED
            self.state["next_probe_ts"] = 0.0
        else:
            self.state["state"] = STATE_YELLOW
            if self.config["enabled"]:
                self.state["next_probe_ts"] = at + self._retry_delay_s()
            else:
                self.state["next_probe_ts"] = 0.0
        return self.snapshot()

    def snapshot(self) -> dict:
        return dict(self.state)


class SessionCheckDaemon(threading.Thread):
    """Dedicated daemon thread; never runs probes on the GUI thread."""

    POLL_S = 0.5

    def __init__(self, config: dict | None, probe_fn, *,
                 state_dir=None, on_change=None, now=None, rand=None,
                 parent_logger=None):
        super().__init__(name="mtkgui-session-check", daemon=True)
        self._lock = threading.RLock()
        self.state_dir = Path(state_dir).expanduser() if state_dir else None
        self.probe_fn = probe_fn
        self.on_change = on_change
        self.logger = parent_logger
        self._stop_event = threading.Event()
        self._wake = threading.Event()
        self._upload_active = False
        self._in_flight = False
        state = load_state(self.state_dir)
        self.machine = SessionCheckMachine(config, state, now=now, rand=rand)
        with self._lock:
            self.machine.arm()
            save_state(self.machine.snapshot(), self.state_dir)

    # -------------------------------------------------- external hooks
    def reload_config(self, config: dict) -> None:
        with self._lock:
            self.machine.apply_config(config)
            save_state(self.machine.snapshot(), self.state_dir)
            self._wake.set()

    @property
    def upload_active(self) -> bool:
        return self._upload_active

    @upload_active.setter
    def upload_active(self, active: bool) -> None:
        self._upload_active = bool(active)
        if active:
            # An upload overlapping a pending probe wins: skip the probe.
            with self._lock:
                self.machine.state["next_probe_ts"] = max(
                    float(self.machine.state.get("next_probe_ts") or 0.0),
                    self.machine._now_ts() + 1.0)
            self._wake.set()

    def manual_result(self, ok: bool, error: str = "") -> dict:
        """Upload / Test Connection result is equivalent to one check."""
        with self._lock:
            if ok:
                snap = self.machine.record_success(manual=True)
            else:
                snap = self.machine.record_failure(error=error)
            save_state(snap, self.state_dir)
            self._wake.set()
            self._notify(snap)
            return snap

    def stop(self) -> None:
        self._stop_event.set()
        self._wake.set()

    def _notify(self, snap: dict) -> None:
        if self.on_change is None:
            return
        try:
            self.on_change(dict(snap))
        except Exception:             # noqa: BLE001 - UI callback never kills
            pass

    def run(self) -> None:
        while not self._stop_event.is_set():
            fired = False
            with self._lock:
                due = self.machine.due()
                if (due and not self._in_flight and not self._upload_active
                        and self.probe_fn is not None):
                    self._in_flight = True
                    fired = True
                    self.machine.state["next_probe_ts"] = 0.0
            if fired:
                ok, error = False, "probe not run"
                try:
                    result = self.probe_fn()
                    if isinstance(result, tuple):
                        ok, error = bool(result[0]), str(result[1] or "")
                    else:
                        ok, error = bool(result), ""
                except Exception as exc:  # noqa: BLE001 - report as failure
                    ok, error = False, str(exc) or exc.__class__.__name__
                with self._lock:
                    self._in_flight = False
                    if self._upload_active:
                        # upload won the race; keep the upload's result
                        self.machine.arm()
                        snap = self.machine.snapshot()
                    elif ok:
                        snap = self.machine.record_success()
                    else:
                        snap = self.machine.record_failure(error=error)
                    save_state(snap, self.state_dir)
                    self._notify(snap)
                continue
            self._wake.wait(self.POLL_S)
            self._wake.clear()


__all__ = [
    "STATE_GREEN", "STATE_GREY", "STATE_NAME", "STATE_RED", "STATE_YELLOW",
    "STATES", "SessionCheckDaemon", "SessionCheckMachine", "default_state",
    "load_state", "save_state", "state_path",
]