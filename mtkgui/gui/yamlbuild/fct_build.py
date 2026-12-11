# -*- coding: utf-8 -*-
"""fct_build — Build FCT Test Work Flow Sequence (block 07, P3-B3
PREPARATION phase: DATA MODEL + INTERFACE LAYER ONLY).

This module defines the FCT sequence STRUCTURE per
docs/fct/B3-FCT-Preparation-Spec.md (§5):

* the four step types (MESSAGE_CHECK / GUI_CONFIRM / CLI_RUN /
  EXTERNAL_TOOL) and their fields;
* the configurable keyword tables (positive = pass-class, negative =
  fail-class, negative-wins rule DOCUMENTED here, APPLIED by a later
  execution phase);
* the pure skeleton generator for the fixed production spine
  ICT -> Flash FAT -> FCT body -> Flash OOBE -> teardown;
* YAML (de)serialization for standalone sequence documents;
* the mapping to the EXISTING project YAML ``fct_test_cases`` shape so
  published sequences load through the current chain unchanged
  (`project_config._fct_step_from_yaml`).

RED LINE (P3-B3): this module contains NO execution logic — no
channel I/O, no message judging, no verdict computation, no Qt.  The
execution engine is a later phase built on top of these structures.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import yaml

from mtkgui.engine.step_types import (
    CATEGORY_BLUETOOTH,
    CATEGORY_CONSOLE,
    CATEGORY_EXTERNAL_GUI,
    CATEGORY_MESSAGE,
    CATEGORY_OPERATION,
    CATEGORY_ORDER,
    CATEGORY_TRANSFER,
    CATEGORY_WIFI,
    STEP_CATEGORIES,
    STEP_TYPE_TO_KIND,
    valid_type,
)

# ---------------------------------------------------------------------------
# vocabulary (M160 unified category + type taxonomy)
# ---------------------------------------------------------------------------
#: failure handling after the final retry
ON_FAIL_ABORT = "abort"
ON_FAIL_CONTINUE = "continue"
ON_FAIL_POLICIES = (ON_FAIL_ABORT, ON_FAIL_CONTINUE)

#: legacy sequence marker kept on FctSequence only (the document header);
#: a step no longer carries a flash mode - ``ExternalGui.flash`` and
#: ``Console.cli`` replace the old FLASH step.
SEQUENCE_FLASH_MODES = ("gui", "cli")

#: built-in actions and their DEFAULT args.  A step overrides any subset
#: in ``params["args"]``; a missing arg keeps the historic behaviour, so
#: every old YAML runs exactly as before (fully backward compatible).
ACTION_DEFAULTS = {
    "sftp_get": {"remove_remote_file": True, "create_local_dir": True,
                 "timeout_s": 0.0, "retries": 0},
    "sftp_put": {"timeout_s": 0.0, "retries": 0},
    "host_cli": {"timeout_s": 30.0, "retries": 0, "cwd": "", "shell": ""},
    "power_on": {"timeout_s": 0.0},
    "power_off": {"timeout_s": 0.0},
    "dialog": {"style": "ok", "send_yes": "y", "send_no": "n",
               "answer_timeout_s": 0.0},
    "serial_push": {"timeout_s": 300.0},
    "serial_put": {"timeout_s": 600.0},
    "serial_pull": {"timeout_s": 600.0},
    "rf": {"timeout_s": 30.0},
    "op": {"timeout_s": 0.0},
}
ACTION_NAMES = tuple(ACTION_DEFAULTS)

#: sequence-level configurable keyword tables (spec §5.3) — the
#: positive / negative match lists a later execution phase applies
#: (case-insensitive substring match, negative-wins rule)
DEFAULT_KEYWORD_PASS = ("pass", "passed", "success", "succeed", "ok",
                        "done", "complete")
DEFAULT_KEYWORD_FAIL = ("fail", "failed", "failure", "error", "timeout",
                        "abort", "exception", "refused")

#: op step names reused from the engine catalog (spine anchors)
OP_POWER_OFF = "Power Off DUT"
OP_RESET_INSTRUMENTS = "Reset Instruments"

#: Operation sub-type -> the OP_STEPS name the executor routes on
OP_TYPE_NAMES = {
    "init_instruments": "Init Instruments",
    "reset_instruments": "Reset Instruments",
    "fixture_ready": "Fixture Ready",
    "power_on": "Power On DUT",
    "power_off": "Power Off DUT",
    "daq_ai_start": "DAQ AI Start",
    "daq_ai_end": "DAQ AI End",
    "delay": "Delay",
}


# ---------------------------------------------------------------------------
# data model
# ---------------------------------------------------------------------------
#: operator-facing names of a freshly added step.  They are intentionally
#: plain-language placeholders (never a fake test): the editor must still
#: fill the command / expectation before the row can run.
_DEFAULT_STEP_NAMES = {
    (CATEGORY_OPERATION, "init_instruments"): "Init instruments",
    (CATEGORY_OPERATION, "reset_instruments"): "Reset instruments",
    (CATEGORY_OPERATION, "fixture_ready"): "Fixture ready",
    (CATEGORY_OPERATION, "power_on"): "Power On DUT",
    (CATEGORY_OPERATION, "power_off"): "Power Off DUT",
    (CATEGORY_OPERATION, "daq_ai_start"): "DAQ AI start",
    (CATEGORY_OPERATION, "daq_ai_end"): "DAQ AI end",
    (CATEGORY_OPERATION, "delay"): "Delay",
    (CATEGORY_CONSOLE, "serial"): "Console serial: command + expect",
    (CATEGORY_CONSOLE, "ssh"): "Console SSH: command + expect",
    (CATEGORY_CONSOLE, "cli"): "Host CLI command",
    (CATEGORY_MESSAGE, "ok"): "Operator OK",
    (CATEGORY_MESSAGE, "yesno"): "Operator Yes / No",
    (CATEGORY_MESSAGE, "gostop"): "Operator Go / Stop",
    (CATEGORY_MESSAGE, "ok_console"): "Console message: OK",
    (CATEGORY_MESSAGE, "yesno_console"): "Console message: Yes / No",
    (CATEGORY_MESSAGE, "gostop_console"): "Console message: Go / Stop",
    (CATEGORY_TRANSFER, "sftp_put"): "SFTP: push file to DUT",
    (CATEGORY_TRANSFER, "sftp_get"): "SFTP: pull file from DUT",
    (CATEGORY_TRANSFER, "serial_put"): "Serial: push file to DUT",
    (CATEGORY_TRANSFER, "serial_pull"): "Serial: pull file from DUT",
    (CATEGORY_EXTERNAL_GUI, "flash"): "Flash firmware GUI",
    (CATEGORY_EXTERNAL_GUI, "test"): "External test GUI",
    (CATEGORY_WIFI, "scan"): "Wi-Fi scan / RSSI",
    (CATEGORY_WIFI, "ping"): "Wi-Fi ping",
    (CATEGORY_WIFI, "iperf"): "Wi-Fi iPerf",
    (CATEGORY_BLUETOOTH, "rssi"): "Bluetooth RSSI",
    (CATEGORY_BLUETOOTH, "pair"): "Bluetooth pair",
    (CATEGORY_BLUETOOTH, "tone"): "Bluetooth tone",
}

#: operator-facing Type label (table cell + editor combo).  The raw
#: ``type`` stays the stored value; this label is presentation only.
FCT_TYPE_LABELS = {
    (CATEGORY_OPERATION, "init_instruments"): "Init Instruments",
    (CATEGORY_OPERATION, "reset_instruments"): "Reset Instruments",
    (CATEGORY_OPERATION, "fixture_ready"): "Fixture Ready",
    (CATEGORY_OPERATION, "power_on"): "Power On DUT",
    (CATEGORY_OPERATION, "power_off"): "Power Off DUT",
    (CATEGORY_OPERATION, "daq_ai_start"): "DAQ AI Start",
    (CATEGORY_OPERATION, "daq_ai_end"): "DAQ AI End",
    (CATEGORY_OPERATION, "delay"): "Delay",
    (CATEGORY_CONSOLE, "serial"): "Console Serial",
    (CATEGORY_CONSOLE, "ssh"): "Console SSH",
    (CATEGORY_CONSOLE, "cli"): "Host PC Terminal",
    (CATEGORY_MESSAGE, "ok"): "Message OK",
    (CATEGORY_MESSAGE, "yesno"): "Message Yes / No",
    (CATEGORY_MESSAGE, "gostop"): "Message Go / Stop",
    (CATEGORY_MESSAGE, "ok_console"): "Message OK (Console)",
    (CATEGORY_MESSAGE, "yesno_console"): "Message Yes / No (Console)",
    (CATEGORY_MESSAGE, "gostop_console"): "Message Go / Stop (Console)",
    (CATEGORY_TRANSFER, "sftp_put"): "SFTP Push",
    (CATEGORY_TRANSFER, "sftp_get"): "SFTP Pull",
    (CATEGORY_TRANSFER, "serial_put"): "Serial Push",
    (CATEGORY_TRANSFER, "serial_pull"): "Serial Pull",
    (CATEGORY_EXTERNAL_GUI, "flash"): "Firmware Flash",
    (CATEGORY_EXTERNAL_GUI, "test"): "External Test GUI",
    (CATEGORY_WIFI, "scan"): "Wi-Fi Scan",
    (CATEGORY_WIFI, "ping"): "Wi-Fi Ping",
    (CATEGORY_WIFI, "iperf"): "Wi-Fi iPerf",
    (CATEGORY_BLUETOOTH, "rssi"): "Bluetooth RSSI",
    (CATEGORY_BLUETOOTH, "pair"): "Bluetooth Pair",
    (CATEGORY_BLUETOOTH, "tone"): "Bluetooth Tone",
}

#: the 8 editor templates (module-level grouping, not a new taxonomy)
TEMPLATE_OPERATION = "Operation"
TEMPLATE_CONSOLE = "Console serial / SSH"
TEMPLATE_CONSOLE_CLI = "Console CLI"
TEMPLATE_MESSAGE = "Message"
TEMPLATE_TRANSFER = "Transfer"
TEMPLATE_EXTERNAL_GUI = "ExternalGui"
TEMPLATE_WIFI = "Wi-Fi"
TEMPLATE_BLUETOOTH = "Bluetooth"
FCT_TEMPLATES = (
    TEMPLATE_OPERATION,
    TEMPLATE_CONSOLE,
    TEMPLATE_CONSOLE_CLI,
    TEMPLATE_MESSAGE,
    TEMPLATE_TRANSFER,
    TEMPLATE_EXTERNAL_GUI,
    TEMPLATE_WIFI,
    TEMPLATE_BLUETOOTH,
)

#: 9 standard operations exposed by the Add Step menu.  Each entry maps
#: to the existing (category, type) atom; no new step type is invented.
STANDARD_OPERATIONS = (
    ("Init Instruments", CATEGORY_OPERATION, "init_instruments"),
    ("Reset Instruments", CATEGORY_OPERATION, "reset_instruments"),
    ("Fixture Ready", CATEGORY_OPERATION, "fixture_ready"),
    ("Power On DUT", CATEGORY_OPERATION, "power_on"),
    ("Power Off DUT", CATEGORY_OPERATION, "power_off"),
    ("Message OK", CATEGORY_MESSAGE, "ok"),
    ("Message Yes / No", CATEGORY_MESSAGE, "yesno"),
    ("Message Go / Stop", CATEGORY_MESSAGE, "gostop"),
    ("Delay", CATEGORY_OPERATION, "delay"),
)


def fct_type_label(category: str, sub_type: str) -> str:
    """Operator-facing label for one ``(category, type)`` atom."""
    return FCT_TYPE_LABELS.get((str(category), str(sub_type)),
                               str(sub_type).replace("_", " ").title())


def fct_template(category: str, sub_type: str) -> str:
    """The one editor template that owns a ``(category, type)`` atom."""
    category = str(category)
    sub_type = str(sub_type)
    if category == CATEGORY_OPERATION:
        return TEMPLATE_OPERATION
    if category == CATEGORY_CONSOLE:
        return (TEMPLATE_CONSOLE_CLI if sub_type == "cli"
                else TEMPLATE_CONSOLE)
    if category == CATEGORY_MESSAGE:
        return TEMPLATE_MESSAGE
    if category == CATEGORY_TRANSFER:
        return TEMPLATE_TRANSFER
    if category == CATEGORY_EXTERNAL_GUI:
        return TEMPLATE_EXTERNAL_GUI
    if category == CATEGORY_WIFI:
        return TEMPLATE_WIFI
    if category == CATEGORY_BLUETOOTH:
        return TEMPLATE_BLUETOOTH
    return TEMPLATE_OPERATION


def is_product_test(category: str) -> bool:
    """True when a category row judges the DUT (not a structure row).

    Operation and Message rows only prove a step completed; Console,
    Transfer, ExternalGui, Wi-Fi and Bluetooth rows judge the DUT and
    count towards the overall result.
    """
    return str(category) in (
        CATEGORY_CONSOLE, CATEGORY_TRANSFER,
        CATEGORY_EXTERNAL_GUI, CATEGORY_WIFI, CATEGORY_BLUETOOTH)


def default_fct_step_params(category: str, sub_type: str) -> dict:
    """The smallest executable parameter skeleton for one step type.

    A plain data helper (no Qt, no I/O) so the panel, the tests and any
    future importer create the SAME defaults.  The defaults carry the
    routing marker the executor needs; they never invent a command,
    expectation, SSID, address or threshold - those stay empty and the
    row is refused until the operator supplies its evidence.
    """
    category = str(category or "")
    sub_type = str(sub_type or "")
    if category == CATEGORY_OPERATION:
        params = {"op": OP_TYPE_NAMES.get(sub_type, sub_type)}
        if sub_type == "delay":
            params["fct_delay_ms"] = 1000
        return params
    if category == CATEGORY_CONSOLE:
        if sub_type == "cli":
            return {"fct_host_cmd": {"cmd": "", "cmd_windows": "",
                                     "cwd": ""},
                    "capture_enabled": False,
                    "capture_fail_wins": True,
                    "case_sensitive": True,
                    "capture_timeout": 30.0}
        return {"fct_console": True, "kind": "console",
                "wait_enabled": False, "wait_pattern": "",
                "wait_timeout": 30.0,
                "send_enabled": False, "send": "", "send_timeout": 4.0,
                "capture_enabled": False, "capture_fail_wins": True,
                "capture_is_expected": True, "case_sensitive": True,
                "capture_timeout": 30.0}
    if category == CATEGORY_MESSAGE:
        style = ("ok" if sub_type.startswith("ok")
                 else "gostop" if sub_type.startswith("gostop")
                 else "yesno")
        params = {"style": style, "message": "",
                  "message_timeout_s": 0.0}
        if sub_type.endswith("_console"):
            params.update({"console_dialog": True,
                           "wait_pattern": "", "wait_timeout": 0.0,
                           "send": "\n", "send_enabled": True})
        return params
    if category == CATEGORY_TRANSFER:
        if sub_type in ("sftp_put", "sftp_get"):
            return {"kind": sub_type, "action": sub_type,
                    "local": "", "remote": ""}
        direction = "pull" if sub_type == "serial_pull" else "push"
        return {"local": "", "remote": "",
                "fct_serial_transfer": {
                    "direction": direction, "local": "", "remote": "",
                    "baud": 0, "console_baud": 115200}}
    if category == CATEGORY_EXTERNAL_GUI:
        if sub_type == "flash":
            return {"slot": "fat", "style": "gostop",
                    "message": "Flash the firmware, then click Go when done",
                    "flash_gui_path": "", "flash_gui_prompt": ""}
        return {"style": "yesno",
                "message": "Run the external test, then click Yes if it passed"}
    if category == CATEGORY_WIFI:
        if sub_type == "iperf":
            return {"tool_family": "wifi", "fct_wifi_iperf": {
                "tool": "iperf3", "server_ip": "", "min_mbps": 10.0,
                "duration": 10}}
        return {"tool_family": "wifi", "fct_rf": {
            "mode": "full_stack" if sub_type == "ping" else "rssi_only"}}
    if category == CATEGORY_BLUETOOTH:
        mode = {"rssi": "rssi_only", "pair": "pair_connect",
                "tone": "a2dp_sink"}.get(sub_type, "rssi_only")
        return {"tool_family": "bluetooth", "fct_rf": {"mode": mode}}
    return {}


def no_timeout_step(category: str, sub_type: str) -> bool:
    """True for rows that carry no timeout of their own.

    M201: Message / ExternalGui / Transfer / Delay rows are operator
    gates or fixed actions, and Console rows read their timeout from the
    capture / wait fields instead of a step timeout.
    """
    return (category in (CATEGORY_MESSAGE, CATEGORY_EXTERNAL_GUI,
                         CATEGORY_TRANSFER)
            or (category == CATEGORY_CONSOLE
                and sub_type in ("serial", "ssh"))
            or sub_type == "delay")


def default_fct_step(category: str, sub_type: str) -> FctStep:
    """A new editable step with the routing defaults of its type."""
    no_timeout = no_timeout_step(category, sub_type)
    return FctStep(
        name=_DEFAULT_STEP_NAMES.get(
            (category, sub_type), f"New {sub_type}"),
        category=category, type=sub_type,
        timeout_s=0.0 if no_timeout else 30.0,
        params=default_fct_step_params(category, sub_type))


@dataclass
class FctStep:
    """One FCT sequence step (spec §5.2).  Pure data — no behavior."""

    name: str
    category: str = CATEGORY_MESSAGE
    type: str = "ok"
    channel: str = ""                 # console channel key ("" = dialog/host)
    command: str = ""                 # Console.cli / host payload
    expect_pass: list = field(default_factory=list)
    expect_fail: list = field(default_factory=list)
    #: seconds; 0 = wait forever / no timeout.  ``None`` resolves from
    #: the row's type in :meth:`__post_init__` so a row built in code and
    #: the same row re-read from YAML always agree.
    timeout_s: float | None = None
    #: M201 Node 06: per-row stop policy.  False = a FAIL/ERROR row is
    #: recorded and the run continues; True = the whole run stops
    #: immediately (same semantics as the main Stop button).
    stop_on_fail: bool = False
    #: M201 Node 06: a Not test row is published with enable=False and
    #: is skipped by the Test Work Flow runner.  Not test rows never
    #: count as product tests.
    not_tested: bool = False

    def __post_init__(self) -> None:
        if self.timeout_s is None:
            self.timeout_s = (0.0 if no_timeout_step(self.category,
                                                    self.type) else 30.0)
    #: Deprecated: kept only so old in-memory builders do not crash.
    #: They are no longer edited, serialized or used by the runner.
    retries: int = 0
    on_fail: str = ON_FAIL_CONTINUE
    depends: list = field(default_factory=list)
    resource: str = ""                # Channel-Allocation / inventory ref
    params: dict = field(default_factory=dict)
    #: M50: shared parameters are NOT copied into the step - they are
    #: referenced at runtime (``equipment.dut.ssh.ip`` ...); a step-level
    #: override wins when set (see :mod:`mtkgui.engine.ref_resolver`).
    ref: dict = field(default_factory=dict)
    override: dict = field(default_factory=dict)

    def is_test(self) -> bool:
        """True when this row judges the DUT (structure rows are not)."""
        return is_product_test(self.category)

    def template(self) -> str:
        """Editor template of this atom (8-template vocabulary)."""
        return fct_template(self.category, self.type)

    def type_label(self) -> str:
        """Operator-facing Type cell text."""
        return fct_type_label(self.category, self.type)

    def to_dict(self) -> dict:
        """YAML-safe plain dict (full field set, stable order).

        The step is published as ``category`` + ``type`` only: the
        legacy ``step_type`` / ``interact|action|dialog`` vocabulary is
        gone (M160).  ``retries`` / ``depends`` / ``on_fail`` are NOT
        published any more (M201 Node 06 removed them from the model).
        """
        out = {
            "name": self.name,
            "category": self.category, "type": self.type,
            "channel": self.channel,
            "command": self.command,
            "expect_pass": list(self.expect_pass),
            "expect_fail": list(self.expect_fail),
            "timeout_s": float(self.timeout_s),
            "stop_on_fail": bool(self.stop_on_fail),
            "not_tested": bool(self.not_tested),
            "resource": self.resource, "params": dict(self.params),
        }
        if self.ref:
            out["ref"] = dict(self.ref)
        if self.override:
            out["override"] = dict(self.override)
        return out

    @classmethod
    def from_dict(cls, data: dict) -> "FctStep":
        """Restore a step (tolerant: missing keys keep the defaults).

        Only ``category`` / ``type`` are read; a legacy ``step_type``
        key is ignored (the loader rejects such documents instead of
        silently migrating them).  ``stop_on_fail`` defaults to False;
        a legacy ``on_fail`` value is ignored so a pre-M201 document
        cannot silently keep aborting.
        """
        data = dict(data or {})
        params = dict(data.get("params") or {})
        category = str(data.get("category", "") or "")
        sub_type = str(data.get("type", "") or "")
        no_timeout = no_timeout_step(category, sub_type)
        # M201: on_fail is retired.  A pre-M201 marker without the new
        # flag opens with the new default (continue); it must not
        # silently inherit the old builder's global abort.
        stop_on_fail = bool(data.get("stop_on_fail", False))
        # Current plans built before the editor wrote both forms carry
        # the keyword only in params.expect_pass_re / expect_fail_re.
        # Promote it to the step field so the table, validation and
        # executor all see the same expectation.
        expect_pass = [str(k) for k in (data.get("expect_pass") or [])]
        expect_fail = [str(k) for k in (data.get("expect_fail") or [])]
        if not expect_pass and str(params.get("expect_pass_re") or ""):
            expect_pass = [str(params["expect_pass_re"])]
        if not expect_fail and str(params.get("expect_fail_re") or ""):
            expect_fail = [str(params["expect_fail_re"])]
        if (bool(params.get("wait_enabled"))
                and not str(params.get("wait_pattern") or "")
                and str(params.get("expect_pass_re") or "")):
            params["wait_pattern"] = str(params["expect_pass_re"])
        # Current plans carry the SFTP discriminator in params.action
        # (the editor wrote that before kind existed).  The executor
        # routes on kind, so mirror it into the canonical key.
        if sub_type in ("sftp_put", "sftp_get"):
            params["kind"] = str(params.get("kind") or params.get("action")
                                 or sub_type)
        # Serial transfer is driven by params.fct_serial_transfer; a
        # hand-written current YAML may only carry the top-level paths.
        command = str(data.get("command", "") or "")
        if (category == CATEGORY_CONSOLE and sub_type == "cli"
                and not command):
            host = params.get("fct_host_cmd")
            if isinstance(host, dict):
                command = str(host.get("cmd") or host.get("cmd_windows")
                              or "")
        if (category == CATEGORY_TRANSFER
                and sub_type in ("serial_put", "serial_pull")):
            nested = params.get("fct_serial_transfer")
            if not isinstance(nested, dict) or not nested:
                nested = {
                    "direction": ("pull" if sub_type == "serial_pull"
                                  else "push"),
                    "local": str(params.get("local") or ""),
                    "remote": str(params.get("remote") or ""),
                    "baud": 0, "console_baud": 115200,
                }
                params["fct_serial_transfer"] = nested
            params.setdefault("local", str(nested.get("local") or ""))
            params.setdefault("remote", str(nested.get("remote") or ""))
        return cls(
            name=str(data.get("name", "")),
            category=category,
            type=sub_type,
            channel=str(data.get("channel", "")),
            command=command,
            expect_pass=expect_pass,
            expect_fail=expect_fail,
            timeout_s=0.0 if no_timeout
            else float(data.get("timeout_s", 30.0) or 0.0),
            stop_on_fail=bool(stop_on_fail),
            not_tested=bool(data.get("not_tested", False)),
            retries=int(data.get("retries", 0) or 0),
            on_fail=str(data.get("on_fail", ON_FAIL_CONTINUE)),
            depends=[str(d) for d in (data.get("depends") or [])],
            resource=str(data.get("resource", "")),
            params=params,
            ref=dict(data.get("ref") or {}),
            override=dict(data.get("override") or {}),
        )

    def validate(self, sibling_names: set | None = None) -> list:
        """Spec §5.2 validation -> list of error strings (empty=ok)."""
        errors: list = []
        if not self.name.strip():
            errors.append("step name must not be empty")
        if self.category not in CATEGORY_ORDER:
            errors.append(f"step {self.name!r}: unknown category "
                          f"{self.category!r}")
        elif not valid_type(self.category, self.type):
            errors.append(f"step {self.name!r}: type {self.type!r} is not "
                          f"valid for category {self.category!r}")
        if self.timeout_s < 0:
            errors.append(f"step {self.name!r}: timeout_s must be >= 0")
        if self.not_tested:
            # A Not test row is intentionally incomplete: Node 05 / the
            # Test Work Flow FCT table skip it, so its payload is not
            # required to be executable.
            return errors
        if (self.category == CATEGORY_CONSOLE and self.type == "cli"
                and not self.command.strip()):
            errors.append(f"step {self.name!r}: Console.cli requires a "
                          "command")
        params = dict(self.params or {})
        if (self.category == CATEGORY_EXTERNAL_GUI
                and self.type == "flash"):
            slot = str(params.get("slot", ""))
            imported = bool(params.get("firmware_item_id"))
            if slot not in ("fat", "oobe") and not imported:
                errors.append(f"step {self.name!r}: ExternalGui.flash "
                              "requires params.slot in ('fat', 'oobe')")
            # A blank flash_gui_path is an operator-confirmed manual
            # burn (no tool launch); a non-blank path is a tool-driven
            # row.  Node 03 items carry their own method / path.
        if self.category == CATEGORY_TRANSFER:
            channel = str(self.channel or "").strip()
            if not channel:
                errors.append(f"step {self.name!r}: transfer requires a "
                              "configured console / SSH channel")
            bundle = params.get("fct_serial_push")
            if isinstance(bundle, dict) and bundle:
                files = bundle.get("files")
                if not isinstance(files, list) or not files:
                    errors.append(f"step {self.name!r}: serial push bundle "
                                  "has no files")
            else:
                nested = params.get("fct_serial_transfer")
                nested = nested if isinstance(nested, dict) else {}
                local = str(params.get("local")
                            or nested.get("local") or "").strip()
                remote = str(params.get("remote")
                             or nested.get("remote") or "").strip()
                if not local or not remote:
                    errors.append(f"step {self.name!r}: set both Local and "
                                  "Remote paths")
        # M50: every reference must be a dotted ``equipment.`` path that
        # matches the Equipment schema (value checks need the project yaml
        # and run in :func:`ref_resolver.validate_refs`).
        from mtkgui.engine.ref_resolver import EQUIPMENT_PATHS, is_ref
        for field_key, path in (self.ref or {}).items():
            text = str(path or "").strip()
            if not text:
                errors.append(f"step {self.name!r}: empty reference for "
                              f"{field_key!r}")
            elif not is_ref(text):
                errors.append(f"step {self.name!r}: {field_key} {text!r} is "
                              "not an equipment reference")
            elif text not in EQUIPMENT_PATHS:
                errors.append(f"step {self.name!r}: unknown reference "
                              f"{text!r}")
        return errors


# ---------------------------------------------------------------------------
# unified model helpers (type / action / args / legacy normalization)
# ---------------------------------------------------------------------------
def deploy_config_state(params: dict) -> tuple:
    """M215: ``(serial_deploy, files)`` from the node-07 parameters.

    Reads the new ``fct_steps_yaml`` runtime block first, then the legacy
    ``fct_test_config_yaml``.  The value feeds the node-06 yellow banner
    ("deploy is on but the file list is empty") - it never raises.
    """
    from mtkgui.engine.fct_test_config import FctTestConfig

    def _text(value) -> str:
        if isinstance(value, (list, tuple)):
            return "\n".join(str(line) for line in value)
        return str(value or "")

    def _files(raw) -> list:
        return [dict(entry) for entry in (raw or [])
                if isinstance(entry, dict)]

    steps_text = _text((params or {}).get("fct_steps_yaml"))
    if steps_text.strip():
        try:
            node = yaml.safe_load(steps_text) or {}
            console = ((((node.get("fct") or {}).get("runtime") or {})
                        .get("console")) or {})
            return (bool(console.get("serial_deploy")),
                    _files(console.get("serial_deploy_files")))
        except yaml.YAMLError:
            return False, []
    legacy_text = _text((params or {}).get("fct_test_config_yaml"))
    if legacy_text.strip():
        try:
            node = yaml.safe_load(legacy_text) or {}
            cfg = FctTestConfig.from_dict(
                node.get("fct_test_config") or {})
            return (bool(cfg.console.serial_deploy),
                    _files(cfg.console.serial_deploy_files))
        except yaml.YAMLError:
            return False, []
    return False, []


def action_name(step) -> str:
    """The registry name of an action step (''-free fallback: 'op')."""
    p = dict(getattr(step, "params", None) or {})
    action = str(p.get("action", "") or "")
    if action in ("sftp_get", "sftp_put"):
        return action
    if p.get("fct_host_cmd") is not None:
        return "host_cli"
    if p.get("fct_serial_push") is not None:
        return "serial_push"
    xfer = p.get("fct_serial_transfer")
    if xfer is not None:
        direction = str((xfer or {}).get("direction") or "push").lower()
        return "serial_pull" if direction == "pull" else "serial_put"
    if (p.get("fct_rf") is not None or p.get("fct_wifi_iperf") is not None
            or p.get("fct_bt_l2ping") is not None):
        return "rf"
    op = str(p.get("op", "") or "")
    if op:
        low = op.lower()
        if "power on" in low:
            return "power_on"
        if "power off" in low:
            return "power_off"
        return "op"
    if p.get("console_dialog") or p.get("style") is not None:
        return "dialog"
    return action or "op"


def action_args(step) -> dict:
    """The EFFECTIVE args of an action step: registry defaults overlaid
    by ``params['args']``.

    ``timeout_s`` has ONE source - the row's own ``timeout_s`` field.  A
    per-step ``params['args']['timeout_s']`` wins when set; otherwise a
    positive row timeout overrides any registry default (M27 P10: the
    visible Timeout column == the executed timeout).  ``retries`` still
    falls back to the step's own field."""
    args = dict(ACTION_DEFAULTS.get(action_name(step)) or {})
    override = (getattr(step, "params", None) or {}).get("args")
    if isinstance(override, dict):
        args.update(override)
    row_to = float(getattr(step, "timeout_s", 0.0) or 0.0)
    has_override = isinstance(override, dict) and bool(
        override.get("timeout_s"))
    if row_to > 0 and not has_override:
        args["timeout_s"] = row_to
    if args.get("retries") in (None, 0):
        args["retries"] = int(getattr(step, "retries", 0) or 0)
    return args


#: the legacy emitter baked ``": '<pattern>' (expected)"`` into step
#: names (e.g. ``"Console login: 'done' (expected)"``).  The pattern now
#: lives in the step params, so the suffix is pure noise and is stripped
#: on normalize (M27 P2 - one-time rename; idempotent).
_LEGACY_NAME_SUFFIX = re.compile(r":\s*'[^']*'\s*\(expected\)\s*$")


def strip_legacy_name_suffix(name: str) -> str:
    """Drop the legacy ``": '<pattern>' (expected)"`` suffix from a step
    (or case) name.  Idempotent: a clean name is returned unchanged."""
    return _LEGACY_NAME_SUFFIX.sub("", str(name or "")).rstrip()


def normalize_fct_steps(steps: list) -> list:
    """Normalize LEGACY steps into the unified model, losslessly.

    * a ``'<name> (wait)'`` pre-step is merged into the following step
      (its pattern / timeout become that step's wait stage) so ONE row
      per test survives;
    * an implicit ``params.confirm_enabled`` becomes an explicit
      ``dialog`` step placed right after it (nothing pops implicitly);
    * exact duplicates are dropped, order preserved (M22 guarantee).
    """
    merged: list = []
    pending = None
    for step in list(steps or []):
        # M27 P2: the old emitter baked the expected pattern into the
        # name - drop that suffix BEFORE the "(wait)" check so both a
        # bare "X (wait)" and "X (wait): 'kw' (expected)" are recognised
        step.name = strip_legacy_name_suffix(getattr(step, "name", ""))
        if str(step.name).endswith(" (wait)"):
            pending = step
            continue
        if pending is not None:
            wp = dict(getattr(pending, "params", None) or {})
            p = dict(getattr(step, "params", None) or {})
            p["wait_enabled"] = True
            if not str(p.get("wait_pattern") or ""):
                p["wait_pattern"] = str(
                    wp.get("expect_pass_re", "") or "")
            if not float(p.get("wait_timeout") or 0.0):
                p["wait_timeout"] = float(
                    getattr(pending, "timeout_s", 10.0) or 10.0)
            step.params = p
            pending = None
        merged.append(step)
    if pending is not None:
        p = dict(getattr(pending, "params", None) or {})
        p["kind"] = "wait"
        pending.name = str(pending.name)[:-len(" (wait)")] or pending.name
        pending.params = p
        merged.append(pending)
    out: list = []
    for step in merged:
        p = dict(getattr(step, "params", None) or {})
        if p.pop("confirm_enabled", False):
            step.params = p
            out.append(step)
            out.append(FctStep(
                name=f"Confirm: {step.name}",
                category=CATEGORY_MESSAGE, type="yesno_console",
                timeout_s=0.0,
                params={"style": "yesno", "console_dialog": True,
                        "message": str(p.get("confirm_message") or step.name),
                        "wait_pattern": "", "wait_timeout": 0.0,
                        "message_timeout_s": 4.0}))
            continue
        out.append(step)
    return dedupe_steps(out)


def dedupe_steps(steps: list) -> list:
    """Drop EXACT duplicates (name + category/type + params), first
    one wins."""
    seen: set = set()
    out: list = []
    for step in steps or []:
        key = (getattr(step, "name", ""), getattr(step, "category", ""),
               getattr(step, "type", ""),
               repr(sorted((getattr(step, "params", None) or {}).items())))
        if key in seen:
            continue
        seen.add(key)
        out.append(step)
    return out


def normalize_fct_cases(cases: list) -> list:
    """Normalize a legacy ``fct_test_cases`` list, one row per step.

    Rows carrying an ``op_params.fct_step`` marker are re-written from
    their normalized step: a ``(wait)`` case merges into the next marker
    case (so one FCT test = one row), an implicit ``confirm_enabled``
    marker gains an explicit dialog row right after it, and exact
    duplicates are dropped.  Rows without a marker (manual standard ops)
    pass through untouched."""
    cases = list(cases or [])
    if not any(((c.get("op_params") or {}) if isinstance(c, dict) else {})
               .get("fct_step") for c in cases):
        return cases
    out: list = []
    pending = None                    # (case, step) of a '(wait)' row
    seen: set = set()
    for c in cases:
        marker = ((c.get("op_params") or {}) if isinstance(c, dict) else {})
        raw = marker.get("fct_step") if isinstance(marker, dict) else None
        if not (isinstance(raw, dict) and raw):
            # manual row (no marker): keep it, but still strip the
            # legacy name suffix (op / teardown rows baked the same way)
            if isinstance(c, dict) and ": '" in str(c.get("name", "")) \
                    and "(expected)" in str(c.get("name", "")):
                c2 = dict(c)
                c2["name"] = strip_legacy_name_suffix(
                    str(c.get("name", "")))
                out.append(c2)
            else:
                out.append(c)
            continue
        step = FctStep.from_dict(raw)
        # M27 P2: strip the legacy suffix before the "(wait)" check (the
        # marker name is normally already clean, but be defensive)
        step.name = strip_legacy_name_suffix(step.name)
        if str(step.name).endswith(" (wait)"):
            pending = (c, step)
            continue                  # merged into the next marker row
        if pending is not None:
            wp = dict(pending[1].params or {})
            p = dict(step.params or {})
            p["wait_enabled"] = True
            if not str(p.get("wait_pattern") or ""):
                p["wait_pattern"] = str(
                    wp.get("expect_pass_re", "") or "")
            if not float(p.get("wait_timeout") or 0.0):
                p["wait_timeout"] = float(
                    pending[1].timeout_s or 10.0)
            step.params = p
            pending = None
        dlg = None
        p = dict(step.params or {})
        if p.pop("confirm_enabled", False):
            step.params = p
            dlg = FctStep(
                name=f"Confirm: {step.name}",
                category=CATEGORY_MESSAGE, type="yesno_console",
                timeout_s=0.0,
                params={"style": "yesno", "console_dialog": True,
                        "message": str(p.get("confirm_message") or step.name),
                        "wait_pattern": "", "wait_timeout": 0.0,
                        "message_timeout_s": 4.0})
        rows = [step] + ([dlg] if dlg is not None else [])
        for s in rows:
            key = (s.name, s.category, s.type,
                   repr(sorted((s.params or {}).items())))
            if key in seen:
                continue
            seen.add(key)
            c2 = dict(c)
            c2["op_params"] = dict(marker)
            c2["op_params"]["fct_step"] = s.to_dict()
            c2["name"] = s.name           # one row = one step name
            out.append(c2)
    if pending is not None:
        # trailing '(wait)' row: keep it as a stand-alone wait step
        _c, step = pending
        p = dict(step.params or {})
        p["kind"] = "wait"
        step.name = str(step.name)[:-len(" (wait)")] or step.name
        step.params = p
        c2 = dict(_c)
        c2["op_params"] = dict(_c.get("op_params") or {})
        c2["op_params"]["fct_step"] = step.to_dict()
        c2["name"] = step.name
        out.append(c2)
    return out


#: M159: who the sequence runs on - the main DUT (today's behaviour) or
#: one slave / daughter board probed through a shared console.
BOARD_ROLE_MAIN = "main"
BOARD_ROLE_SLAVES = ("sensor", "power", "ssd", "wifi", "ble")
BOARD_ROLES = (BOARD_ROLE_MAIN,) + tuple(f"slave:{name}"
                                         for name in BOARD_ROLE_SLAVES)


@dataclass
class FctSequence:
    """One FCT sequence (spec §5.3): keyword tables + ordered steps."""

    name: str
    flash_mode: str = "gui"
    #: M159: main DUT (default) or a slave / daughter board probe
    board_role: str = BOARD_ROLE_MAIN
    keyword_pass: list = field(
        default_factory=lambda: list(DEFAULT_KEYWORD_PASS))
    keyword_fail: list = field(
        default_factory=lambda: list(DEFAULT_KEYWORD_FAIL))
    steps: list = field(default_factory=list)   # list[FctStep]

    def validate(self, equipment=None) -> list:
        """Whole-sequence validation (duplicate names, per-step rules,
        dependency targets, M50 equipment references).

        Args:
            equipment: optional project yaml dict (or its ``equipment``
                       node) used to resolve every step reference; None
                       checks the reference syntax only.
        """
        errors: list = []
        if not self.name.strip():
            errors.append("sequence name must not be empty")
        if self.flash_mode not in SEQUENCE_FLASH_MODES:
            errors.append("flash_mode must be one of "
                          f"{SEQUENCE_FLASH_MODES}")
        if self.board_role not in BOARD_ROLES:
            errors.append(f"board_role must be one of {BOARD_ROLES}")
        # M201: a firmware row's name comes from Node 03; duplicate
        # firmware names are allowed (the id is the identity), so they
        # are excluded from the duplicate-name check.
        named = [s for s in self.steps
                 if s.name.strip()
                 and not (s.params or {}).get("firmware_item_id")]
        names = {s.name for s in named}
        if len(names) != len(named):
            errors.append("duplicate step names in the sequence")
        for step in self.steps:
            errors.extend(step.validate(names))
        # M201: the Node 05 / Test Work Flow rule - a sequence made only
        # of Not test rows has nothing left to run and cannot be locked
        # in.  Unknown/deprecated operation rows do not count as tests.
        if self.steps and all(s.not_tested for s in self.steps):
            errors.append("every FCT row is marked Not test - there is "
                          "nothing left to run")
        if equipment is not None:
            from mtkgui.engine.ref_resolver import validate_refs
            errors.extend(validate_refs(self.steps, equipment))
        return errors

    # ----------------------------------------------------------- YAML IO
    def to_dict(self) -> dict:
        """The `fct_sequence:` document body."""
        return {
            "name": self.name, "flash_mode": self.flash_mode,
            "board_role": self.board_role,
            "keyword_pass": list(self.keyword_pass),
            "keyword_fail": list(self.keyword_fail),
            "steps": [s.to_dict() for s in self.steps],
        }

    def to_yaml(self) -> str:
        """Serialize as a standalone sequence document."""
        return yaml.safe_dump({"fct_sequence": self.to_dict()},
                              sort_keys=False, allow_unicode=True)

    @classmethod
    def from_dict(cls, data: dict) -> "FctSequence":
        """Restore from the `fct_sequence` body (tolerant)."""
        return cls(
            name=str((data or {}).get("name", "")),
            flash_mode=str((data or {}).get("flash_mode", "gui")),
            board_role=str((data or {}).get("board_role",
                                            BOARD_ROLE_MAIN)),
            keyword_pass=[str(k) for k in
                          ((data or {}).get("keyword_pass")
                           or DEFAULT_KEYWORD_PASS)],
            keyword_fail=[str(k) for k in
                          ((data or {}).get("keyword_fail")
                           or DEFAULT_KEYWORD_FAIL)],
            steps=normalize_fct_steps(
                [FctStep.from_dict(d)
                 for d in ((data or {}).get("steps") or [])]),
        )

    @classmethod
    def from_yaml(cls, text: str) -> "FctSequence":
        """Parse a standalone sequence document (missing section ->
        empty-name sequence, validation reports it)."""
        data = yaml.safe_load(text or "") or {}
        return cls.from_dict(data.get("fct_sequence") or {})


# ---------------------------------------------------------------------------
# skeleton generation (spec §5.4) — PURE: data in, sequence out
# ---------------------------------------------------------------------------
def _flash_step(slot: str, flash_mode: str, channel: str,
                command: str, done_kw: str) -> FctStep:
    """The flash stage step for one path.

    ``gui`` is the third-party flash GUI (ExternalGui.flash); ``cli`` is
    the CLI burn path (Console.cli, e.g. uuu.exe).
    """
    name = f"Flash {slot.upper()} Firmware"
    if flash_mode == "gui":
        return FctStep(
            name=name, category=CATEGORY_EXTERNAL_GUI, type="flash",
            channel="", timeout_s=0.0,   # wait for the operator forever
            resource="operator", params={
                "slot": slot, "flash_gui_path": "", "flash_gui_prompt": ""})
    return FctStep(
        name=name, category=CATEGORY_CONSOLE, type="cli", channel=channel,
        command=command, expect_pass=[done_kw],
        expect_fail=list(DEFAULT_KEYWORD_FAIL), resource="operator",
        params={"slot": slot})


def build_fct_sequence(name: str, flash_mode: str = "gui",
                       channel: str = "", cli_command: str = "",
                       cli_done_keyword: str = "done",
                       body_steps: list | None = None,
                       power_steps: list | None = None) -> FctSequence:
    """Generate the fixed production spine (spec §5.4):

    flash stage (GUI_CONFIRM or CLI_RUN per flash_mode) -> FCT body
    (default one MESSAGE_CHECK "All Tests done.") -> OOBE flash ->
    teardown ops.  PURE — nothing here touches a channel.

    Args:
        name:             sequence title.
        flash_mode:       `gui` (human confirm) or `cli` (auto parse).
        channel:          console channel key for the CLI flash path.
        cli_command:      flash command for the CLI path.
        cli_done_keyword: positive keyword marking flash completion.
        body_steps:       optional extra FctStep list between the flash
                          stages (default: one MESSAGE_CHECK).
        power_steps:      M176: optional node-04 power steps prepended to
                          the spine (None keeps the historical output).
    """
    body = list(body_steps) if body_steps else [
        FctStep(name="All Tests done.", category=CATEGORY_MESSAGE, type="ok",
                timeout_s=0.0, params={"message": "All Tests done."}),
    ]
    steps = [
        _flash_step("fat", flash_mode, channel, cli_command,
                    cli_done_keyword),
        *body,
        _flash_step("oobe", flash_mode, channel, cli_command,
                    cli_done_keyword),
        FctStep(name=OP_POWER_OFF, category=CATEGORY_OPERATION,
                type="power_off", timeout_s=0.0,
                params={"op": OP_POWER_OFF}),
        FctStep(name=OP_RESET_INSTRUMENTS, category=CATEGORY_OPERATION,
                type="reset_instruments", timeout_s=0.0,
                params={"op": OP_RESET_INSTRUMENTS}),
    ]
    if power_steps is not None:
        steps = [*power_steps, *steps]
    return FctSequence(name=name, flash_mode=flash_mode, steps=steps)


# ---------------------------------------------------------------------------
# mapping to the EXISTING project YAML fct_test_cases shape (spec §5.6)
# ---------------------------------------------------------------------------
def to_project_fct_cases(sequence: FctSequence) -> list:
    """FctSequence -> the EXISTING `test_workflow.fct_test_cases` list
    shape (kind / name / enable / wait_ms / timeout_ms / op_params) —
    loads through `project_config._fct_step_from_yaml` unchanged."""
    cases: list = []
    for s in sequence.steps:
        kind = STEP_TYPE_TO_KIND.get((s.category, s.type), "MessageOK")
        if s.category == CATEGORY_OPERATION and s.type == "delay":
            kind = "Delay"
        elif (s.category == CATEGORY_CONSOLE and s.type == "cli"
              and (s.params or {}).get("fct_host_cmd") is not None):
            # host CLI row (test PC shell): keep the historic SendtoCLI
            # kind so the console round-trip keeps it in post-RF commands
            kind = "SendtoCLI"
        # the row name IS the step name (unified model): the keywords
        # travel in the step marker, never in the visible name
        name = s.name
        op_params = None
        if s.category == CATEGORY_OPERATION and s.type != "delay":
            op_name = (str((s.params or {}).get("op") or "")
                       or OP_TYPE_NAMES.get(s.type, s.name))
            op_params = {"type": "op", "op": op_name}
        # B4: the full step travels with the case (op_params.fct_step)
        # so the runner routes the row to the fct_exec executor
        marker = dict(op_params or {})
        marker["fct_step"] = s.to_dict()
        cases.append({
            "name": name, "kind": kind,
            "enable": not bool(s.not_tested),
            "not_tested": bool(s.not_tested),
            "wait_ms": 100, "timeout_ms": int(max(s.timeout_s, 1.0)
                                              * 1000),
            "op_params": marker,
        })
    return cases


def from_project_fct_cases(cases: list, name: str = "",
                           flash_mode: str = "gui") -> FctSequence:
    """Reverse mapping: ``fct_test_cases`` -> FctSequence.

    Only the ``op_params.fct_step`` marker is read (M160).  A row
    without a marker, or with an unknown category/type, is REJECTED -
    a legacy document is never silently migrated; the caller turns the
    ``ValueError`` into a load error.
    """
    cases = normalize_fct_cases(cases)
    steps: list = []
    for index, case in enumerate(cases or []):
        marker = (case.get("op_params") or {}).get("fct_step") \
            if isinstance(case, dict) else None
        label = str(case.get("name", "")) if isinstance(case, dict) else ""
        if not isinstance(marker, dict) or not marker:
            raise ValueError(
                f"FCT case {index} ({label!r}) carries no "
                "op_params.fct_step marker — rebuild the sequence in the "
                "FCT builder")
        category = str(marker.get("category") or "")
        sub_type = str(marker.get("type") or "")
        if category not in CATEGORY_ORDER or not valid_type(category,
                                                           sub_type):
            raise ValueError(
                f"FCT case {index} ({label!r}) carries the unknown "
                f"category/type {category!r}/{sub_type!r} — rebuild the "
                "sequence in the FCT builder")
        step = FctStep.from_dict(marker)
        if isinstance(case, dict):
            if not step.name:
                step.name = label
            # The published case owns enable / not_tested; the marker
            # may predate those fields.  A disabled row must show the
            # same Not test state here as in the Test Work Flow table,
            # so the case always wins over a stale marker copy.
            if case.get("not_tested") is not None:
                step.not_tested = bool(case.get("not_tested"))
            elif case.get("enable") is not None:
                step.not_tested = not bool(case.get("enable"))
        steps.append(step)
    return FctSequence(name=name or "FCT Sequence", flash_mode=flash_mode,
                       steps=steps)
