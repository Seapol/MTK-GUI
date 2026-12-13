# -*- coding: utf-8 -*-
"""fct_test_config — P3-B5 data model for the FCT test configuration
(Console / Wi-Fi / Bluetooth tabs of Yaml Build block 07).

Pure data + (de)serialization + validation + the mapping to B4
``FctStep`` markers (op_params.fct_step) so the published project YAML
runs through the EXISTING fct_exec executor unchanged.

RED LINES honoured:
  * no Qt, no channel I/O here (execution lives in fct_test_runner /
    fct_exec);
  * no passwords in code — whatever the operator types travels with
    the project YAML they own (console creds stay OUT; the Wi-Fi
    password is the DUT AP password the station needs to join).

YAML shape (product YAML `fct_test_config:` node):

    fct_test_config:
      dut_type: "linux"
      console:                     # present = configured (no master switch)
        port: "/dev/cu.usbmodem53930099631"
        baudrate: 115200
        login_sequence:            # wait_for / send pairs
          - {wait_for: "login:", send: "root"}
        test_commands:             # name/send/expect/timeout rows
          - {name: Kernel check, send: "uname -a",
             expect_pass: "Linux imx93frdm", timeout: 5}
      wifi:                        # sub-test flags = single source of truth
        interface: "mlan0"          # DUT wireless interface
        driver_load_cmd: ""        # optional DUT-side driver script
        # 1. Scan / RSSI  (both Linux and bare-metal/RTOS DUTs)
        scan_enabled: true
        ap_ssid: "MyHotspot"       # hotspot AP the DUT joins ({{ssid}})
        ap_password: ""            # hotspot password ({{password}})
        ap_ip: ""                  # AP/gateway IP; empty = auto-detect
        host_ip: ""                # Host PC IP; empty = auto-detect
        scan_via: "dut_console"    # host | dut_console (M66 default)
        rssi_min: -70
        scan_timeout: 15
        # 2. Ping  (Linux DUT only): Host->AP, DUT->AP, DUT->Host
        ping_enabled: false
        ping_count: 20
        ping_timeout: 15
        # 3. iPerf throughput: Host server -> DUT client (Linux only)
        iperf_enabled: false
        iperf_tool: "iperf3"       # iperf2 | iperf3
        iperf_min_mbps: 10
        iperf_server_ip: ""        # empty = auto-detect Host LAN IP
        iperf_duration: 10
        iperf_timeout: 15
      bluetooth:                   # sub-test flags = single source of truth
        # 1. RSSI discovery (both Linux and bare-metal/RTOS DUTs)
        rssi_enabled: true
        expected_name: "FRDM-IMX93-DUT"
        rssi_min: -70
        rssi_timeout: 15
        # 2. Pair & connect, optional L2CAP ping (Linux DUT only)
        pair_enabled: false
        pair_timeout: 15
        l2ping_count: 0
        # 3. Tone / music over A2DP, Host source -> DUT sink (Linux only)
        # M45: the played segment is a Start/End range on the wav (no
        # Play-Duration, no Timeout, no auto GUI confirm) - the operator
        # adds their own MessageYesNoToConsole row for the "heard it".
        tone_enabled: false
        test_tone: resources/tones/tone_1khz_6s.wav
        tone_start_s: 0
        tone_end_s: 6
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..gui.yamlbuild.fct_build import FctStep
from .step_types import (
    CATEGORY_BLUETOOTH,
    CATEGORY_CONSOLE,
    CATEGORY_EXTERNAL_GUI,
    CATEGORY_MESSAGE,
    CATEGORY_OPERATION,
    CATEGORY_TRANSFER,
    CATEGORY_WIFI,
)

#: Tera Term baudrate table (M41).  The Console Baudrate combo is
#: EDITABLE like Tera Term, so any positive integer is valid as well -
#: this tuple only seeds the dropdown.
BAUDRATES = (110, 300, 600, 1200, 2400, 4800, 9600, 14400, 19200,
             38400, 57600, 115200, 230400, 460800, 921600)
#: adapter modes (rf_adapters) reused by the per-sub-test orchestration
WIFI_MODES = ("rssi_only", "full_stack")
BT_MODES = ("rssi_only", "pair_connect", "a2dp_sink")
BW_TOOLS = ("iperf2", "iperf3")
#: how the Wi-Fi scan/RSSI is read
WIFI_SCAN_VIA = ("host", "dut_console")
#: default per-sub-test timeout (seconds); minimum 1 s
DEFAULT_RF_TIMEOUT = 15.0

#: FCT DUT power source (block 07 setup):
#:   psu    - the rack PSU (N5747A) powers the DUT, same Power On/Off
#:            operations as ICT;
#:   manual - no PSU: a MessageGoStop prompts the operator to connect the
#:            wall adapter / USB cable before the tests and remove it
#:            afterwards;
#:   none   - the DUT is already powered (no power action at all).
POWER_PSU = "psu"
POWER_MANUAL = "manual"
POWER_NONE = "none"
FCT_POWER_MODES = (POWER_PSU, POWER_MANUAL, POWER_NONE)

DEFAULT_MANUAL_ON_MSG = (
    "Connect the power adapter / USB cable to the DUT, then press GO "
    "to start FCT.")
DEFAULT_MANUAL_OFF_MSG = (
    "FCT finished. Disconnect the power adapter / USB cable, then press "
    "GO.")

#: M159: slave / daughter-board probe commands.  These are the ONLY
#: command lines the reference templates (``assets/templates/
#: fct_slave_*.yaml``) may carry - each one is already part of the
#: shared Linux console command set used by this engine (this module's
#: own ``uname -a`` example, plus lsusb / dmesg | tail / iw dev ... /
#: hciconfig -a / bluetoothctl scan on from the console helpers).
SLAVE_PROBE_COMMANDS = {
    "sensor": ("uname -a", "dmesg | tail"),
    "power": ("lsusb", "dmesg | tail"),
    "ssd": ("dmesg | tail", "uname -a"),
    "wifi": ("iw dev mlan0 info", "iw dev wlan0 scan | grep SSID"),
    "ble": ("hciconfig -a", "bluetoothctl scan on"),
}

#: default operator prompt for a Flash_GUI step (M33): the third-party
#: flash GUI is launched (or reused) and the operator judges the outcome
#: with the Go / Stop dialog.
DEFAULT_FLASH_GUI_MESSAGE = (
    "Flash GUI has been launched. Handle it. When you finished, press "
    "Go if flash success, press Stop if flash failure or error.")

#: M83/C8: default console payload of a MessageOKtoConsole row (the DUT
#: waits on input() - a newline (Enter) unblocks it).
DEFAULT_MESSAGE_SEND_OK = "\n"

#: M83/C8: the six Message kinds (three plain + three *toConsole).
PLAIN_MESSAGE_KINDS = ("MessageOK", "MessageYesNo", "MessageGoStop")
CONSOLE_MESSAGE_KINDS = ("MessageOKtoConsole", "MessageYesNotoConsole",
                         "MessageGoStoptoConsole")
MESSAGE_KINDS = PLAIN_MESSAGE_KINDS + CONSOLE_MESSAGE_KINDS

#: the editor Type labels for the *toConsole kinds (underscored form)
MESSAGE_CONSOLE_STEP_LABELS = ("MessageOK_to_Console",
                               "MessageYesNo_to_Console",
                               "MessageGoStop_to_Console")
#: Type label -> the case-kind spelling used by the engine
LEGACY_MESSAGE_KIND_ALIASES = {
    "MessageOK_to_Console": "MessageOKtoConsole",
    "MessageYesNo_to_Console": "MessageYesNotoConsole",
    "MessageGoStop_to_Console": "MessageGoStoptoConsole",
}


def normalize_message_kind(kind: str) -> str:
    """Fold the editor Type label onto the case-kind spelling."""
    text = str(kind or "")
    return LEGACY_MESSAGE_KIND_ALIASES.get(text, text)


def kind_writes_console(kind: str) -> bool:
    """M83/C8: True only for the three ``*toConsole`` Message kinds.

    The single predicate both engine paths use: a plain Message kind
    must NEVER write to any console (serial or SSH).  Accepts both the
    case-kind spelling and the editor Type label."""
    return normalize_message_kind(kind) in CONSOLE_MESSAGE_KINDS


def message_kind_for(dialog_style: str, console: bool) -> str:
    """Map a Message step's dialog_style (+ console flag) to the on-disk
    ``fct_test_cases`` kind (backward-compatible spelling)."""
    style = str(dialog_style or "")
    if console:
        return {"ok": "MessageOKtoConsole",
                "yesno": "MessageYesNotoConsole"}.get(
            style, "MessageGoStoptoConsole")
    return {"ok": "MessageOK", "yesno": "MessageYesNo"}.get(
        style, "MessageGoStop")


def flash_gui_message(cmd) -> str:
    """M83/C12: the ONE operator prompt of a Flash_GUI row.

    ``flash_gui_prompt`` is the surviving key; a legacy
    ``flash_gui_message`` is migrated into it when the row is edited
    (never rewritten on load), and ``DEFAULT_FLASH_GUI_MESSAGE`` stays
    the final fallback."""
    prompt = str(getattr(cmd, "flash_gui_prompt", "") or "").strip()
    legacy = str(getattr(cmd, "flash_gui_message", "") or "").strip()
    return prompt or legacy or DEFAULT_FLASH_GUI_MESSAGE

#: default per-command timeout (spec §4.1: commands 5 s, driver load
#: 15 s, Wi-Fi join 30 s — configured per row)
DEFAULT_CMD_TIMEOUT = 5.0


# ---------------------------------------------------------------------------
# data model
# ---------------------------------------------------------------------------
@dataclass
class LoginStep:
    """One console login pair: wait for `wait_for`, then `send`."""

    wait_for: str = ""
    send: str = ""

    def to_dict(self) -> dict:
        return {"wait_for": self.wait_for, "send": self.send}


#: console command kinds (P3-B5 v2: the three primitives)
KIND_WAIT = "wait"              # capture until expect_pass matches
KIND_SEND = "send"              # write line(s); verdict Pass ("sent")
KIND_CAPTURE = "capture"        # judge output (send optional); fail-wins
KIND_SFTP_PUT = "sftp_put"      # ssh file transfer DUT <- Host
KIND_SFTP_GET = "sftp_get"      # ssh file transfer DUT -> Host
KIND_MESSAGE = "message"        # Console-domain operator dialog
                                # (MessageOKtoConsole / MessageYesNotoConsole
                                # / MessageGoStoptoConsole): the row WAITS the
                                # expected console message, then notifies the
                                # operator; the row joins the ordered sequence
                                # where it is placed
KIND_HOST = "host"              # run a command ON THE HOST PC (test
                                # station CLI, e.g. start/stop a local
                                # iperf3 server); PASS = exit code 0
KIND_OP = "op"                  # standard operation (Init/Reset Instr.,
                                # Fixture, Power, Delay): the merged
                                # Sequence table carries it with
                                # op_params; it round-trips through
                                # fct_sequence_cases_yaml (never
                                # console.test_commands)
KIND_WIFI_TEST = "wifi_test"    # Wi-Fi reference row (m30b): a Sequence
                                # step that expands to one Wi-Fi sub-test
                                # AT its position (no inline dialog)
KIND_BT_TEST = "bt_test"        # Bluetooth reference row (m30b): expands
                                # to one Bluetooth sub-test at its position
KIND_FLASH_GUI = "flash_gui"    # M33: launch (or reuse) the third-party
                                # firmware flash GUI, then take the operator
                                # Go / Stop answer as the verdict
KIND_DELAY = "delay"            # M35: plain wait row - fixed sleep of
                                # wait_ms, no console / instrument I/O;
                                # the step timeout bounds the wait
KIND_SERIAL_PUT = "serial_put"  # M46: push a Host PC file to the DUT
                                # over the SERIAL console
KIND_SERIAL_PULL = "serial_pull"  # M46: pull a DUT file to the Host PC
                                  # over the SERIAL console
CONSOLE_KINDS = (KIND_WAIT, KIND_SEND, KIND_CAPTURE,
                 KIND_SFTP_PUT, KIND_SFTP_GET, KIND_MESSAGE, KIND_HOST,
                 KIND_DELAY, KIND_SERIAL_PUT, KIND_SERIAL_PULL)

#: M83: the retired "Console: Login to the DUT" row.  The kind / label /
#: editor / Add-menu entry / builder path are gone; a project YAML that
#: still carries the row is REPORTED (never converted, never dropped) so
#: the operator replaces it with Console_serial rows.
RETIRED_CONSOLE_LOGIN_KIND = "console_login"
RETIRED_CONSOLE_LOGIN_TYPE = "Console: Login to the DUT"


def retired_console_login_message(name: str) -> str:
    """M83: the exact blocking message for a legacy login row."""
    return (f"step '{name}': step type '{RETIRED_CONSOLE_LOGIN_TYPE}' was "
            "retired — replace it with Console_serial rows (login prompt → "
            "send user → send password → shell prompt)")


#: M83: row kinds that MUST name a console channel
_CHANNEL_KINDS = (KIND_WAIT, KIND_SEND, KIND_CAPTURE, KIND_SFTP_PUT,
                  KIND_SFTP_GET, KIND_MESSAGE, KIND_SERIAL_PUT,
                  KIND_SERIAL_PULL)


def is_console_row(cmd) -> bool:
    """True when the row talks to the DUT over a console channel."""
    return str(getattr(cmd, "kind", "") or "") in _CHANNEL_KINDS


def channel_problems(rows: list, channel_keys: list | None = None) -> list:
    """M83: per-row console channel validation (build-time ERRORs).

    ``channel_keys`` is the set of channels ADDED on the Console panel
    (connected or not); ``None`` skips the existence / availability
    checks (the engine callers that have no panel).  The builder never
    substitutes a default key."""
    errors: list = []
    rows = list(rows or [])
    serial_need = ssh_need = False
    for index, cmd in enumerate(rows, start=1):
        if not is_console_row(cmd):
            continue
        name = str(getattr(cmd, "name", "") or "")
        key = str(getattr(cmd, "channel", "") or "").strip()
        wants_ssh = str(getattr(cmd, "transport", "") or "") == "ssh"
        if wants_ssh:
            ssh_need = True
        else:
            serial_need = True
        if not key:
            errors.append(
                f"row {index} ({name}): console channel not selected — pick "
                f"one, or open Config DUT Console to add a channel")
            continue
        if wants_ssh and not key.startswith("ssh"):
            errors.append(
                f"row {index} ({name}): console channel '{key}' is a serial "
                f"channel but the row needs an SSH channel")
            continue
        if not wants_ssh and key.startswith("ssh"):
            errors.append(
                f"row {index} ({name}): console channel '{key}' is an SSH "
                f"channel but the row is a serial console row")
            continue
        if channel_keys is not None and key not in channel_keys:
            errors.append(
                f"row {index} ({name}): console channel '{key}' is not "
                f"configured — add it in Config DUT Console")
    if channel_keys is not None:
        keys = [str(k) for k in channel_keys]
        if serial_need and not any(k.startswith("ser") for k in keys):
            errors.append(
                "no console serial channel is configured — click Config DUT "
                "Console to add one")
        if ssh_need and not any(k.startswith("ssh") for k in keys):
            errors.append(
                "no console SSH channel is configured — add ssh1 in Config "
                "DUT Console")
    return errors


#: the labels of the merged "FCT test step" Type column (m30 / m30b /
#: m33).  Each label maps to a ConsoleCommand (or a standard operation)
#: backing.
STEP_TYPE_OPERATION = "Operation"
STEP_TYPE_CONSOLE_SERIAL = "Console_serial"
STEP_TYPE_CONSOLE_SSH = "Console_ssh"
#: M45d: the Type-column names (the internal KIND_SFTP_* action values
#: stay unchanged - serialization / the executor route on them)
STEP_TYPE_SFTP_PUT = "SSH SFTP: Push file to DUT"
STEP_TYPE_SFTP_GET = "SSH SFTP: Pull file from DUT"
#: M45d: pre-rename labels still accepted on load (tolerant read; the
#: old YAML file is never rewritten, it re-emits the new names only on
#: apply-save)
LEGACY_STEP_TYPE_ALIASES = {"SFTP_put": STEP_TYPE_SFTP_PUT,
                            "SFTP_get": STEP_TYPE_SFTP_GET}
#: legacy Type label -> the ConsoleCommand kind it stands for
_LEGACY_SFTP_KINDS = {"SFTP_put": KIND_SFTP_PUT,
                      "SFTP_get": KIND_SFTP_GET}
STEP_TYPE_CONSOLE_CLI = "Console_cli"
STEP_TYPE_MESSAGE = "Message"
#: M33: the third-party firmware flash GUI step (launch / reuse + Go /
#: Stop operator verdict)
STEP_TYPE_FLASH_GUI = "Flash_GUI"
#: M35: plain wait step (fixed sleep, no console interaction)
STEP_TYPE_DELAY = "Delay"
#: the six Wi-Fi/BT reference-row labels (m30b): a Sequence step that
#: expands to the matching sub-test and jumps to its tab for editing.
STEP_TYPE_WIFI_SCAN = "Wifi_Scan"
STEP_TYPE_WIFI_PING = "Wifi_Ping"
STEP_TYPE_WIFI_IPERF = "Wifi_Iperf"
STEP_TYPE_BT_RSSI = "BT_RSSI"
STEP_TYPE_BT_PAIR = "BT_Pair"
STEP_TYPE_BT_TONE = "BT_Tone"
#: M43: STEP_TYPE_DELAY is still a valid step kind but is no longer a
#: standalone Add-menu Type item (Delay lives in the Operation submenu)
#: M46: the two serial-transfer steps also live in the Operation
#: submenu only (never a direct Add Type item).
STEP_TYPE_SERIAL_PUT = "Serial: Push file to DUT"
STEP_TYPE_SERIAL_PULL = "Serial: Pull file from DUT"
STEP_TYPE_LABELS = (STEP_TYPE_OPERATION, STEP_TYPE_CONSOLE_SERIAL,
                    STEP_TYPE_CONSOLE_SSH, STEP_TYPE_SFTP_PUT,
                    STEP_TYPE_SFTP_GET, STEP_TYPE_CONSOLE_CLI,
                    STEP_TYPE_MESSAGE, STEP_TYPE_FLASH_GUI,
                    STEP_TYPE_WIFI_SCAN, STEP_TYPE_WIFI_PING,
                    STEP_TYPE_WIFI_IPERF, STEP_TYPE_BT_RSSI,
                    STEP_TYPE_BT_PAIR, STEP_TYPE_BT_TONE)

#: rf_subtest -> Type label per RF reference-row family (m30b)
_RF_SUBTEST_LABELS = {
    KIND_WIFI_TEST: {"scan": STEP_TYPE_WIFI_SCAN,
                     "ping": STEP_TYPE_WIFI_PING,
                     "iperf": STEP_TYPE_WIFI_IPERF},
    KIND_BT_TEST: {"rssi": STEP_TYPE_BT_RSSI,
                   "pair": STEP_TYPE_BT_PAIR,
                   "tone": STEP_TYPE_BT_TONE},
}

#: default module title for the six RF reference rows (Step column)
_RF_SUBTEST_TITLES = {
    STEP_TYPE_WIFI_SCAN: "Wi-Fi: Scan / RSSI",
    STEP_TYPE_WIFI_PING: "Wi-Fi: Ping",
    STEP_TYPE_WIFI_IPERF: "Wi-Fi: iPerf",
    STEP_TYPE_BT_RSSI: "Bluetooth: RSSI / discovery",
    STEP_TYPE_BT_PAIR: "Bluetooth: Pair & Connect",
    STEP_TYPE_BT_TONE: "Bluetooth: Tone / A2DP",
}


def rf_subtest_for_label(label: str) -> tuple:
    """Reverse lookup: RF Type label -> ``(kind, rf_subtest)``.

    Returns ``("", "")`` for any non-RF label."""
    for kind, subs in _RF_SUBTEST_LABELS.items():
        for subtest, lbl in subs.items():
            if lbl == label:
                return (kind, subtest)
    return ("", "")

#: dialog styles of a message row (ConsoleCommand.dialog_style)
DIALOG_OK = "ok"
DIALOG_YESNO = "yesno"
DIALOG_GOSTOP = "gostop"
DIALOG_STYLES = (DIALOG_OK, DIALOG_YESNO, DIALOG_GOSTOP)

#: project fct_test_cases kind -> message dialog style
#:
#: The three "*toConsole" kinds are the Console-domain operator dialogs
#: (user direction 2026-10-18): the row WAITS the expected console
#: message first, then notifies the operator.  They are DIFFERENT from
#: the plain standard-operation MessageOK / MessageYesNo / MessageGoStop
#: (which never touch the Console).
_CASE_MESSAGE_STYLES = {"MessageOK": DIALOG_OK,
                        "MessageYesNo": DIALOG_YESNO,
                        "MessageGoStop": DIALOG_GOSTOP,
                        "MessageOKtoConsole": DIALOG_OK,
                        "MessageYesNotoConsole": DIALOG_YESNO,
                        "MessageGoStoptoConsole": DIALOG_GOSTOP}

#: message kinds whose row waits for a console message first
_CONSOLE_MESSAGE_KINDS = CONSOLE_MESSAGE_KINDS


def _case_marker(case: dict) -> dict:
    """The full FctStep marker travelling with a page case
    (``op_params.fct_step``), or {} - it carries the COMPLETE step
    (params, timeouts, payloads) and is the lossless sync source."""
    return dict((((case or {}).get("op_params") or {})
                 .get("fct_step")) or {})


def _message_command_from_case(case: dict) -> dict:
    """Page Message* case -> ConsoleCommand dict (the message rows ARE
    fully synced: style, answer payloads, timeout)."""
    kind = str((case or {}).get("kind", ""))
    name = str((case or {}).get("name", ""))
    marker = _case_marker(case)
    params = dict(marker.get("params") or {})
    style = str(params.get("style")
                or _CASE_MESSAGE_STYLES.get(kind, DIALOG_GOSTOP))
    # strip a leading "MessageOK: " style prefix, keep plain names
    # intact ("fat.py: setup confirm" must not lose its prefix).
    # Longest prefix first so "MessageOKtoConsole:" is not stripped by
    # the shorter "MessageOK".
    display = name
    for prefix in ("MessageOKtoConsole", "MessageYesNotoConsole",
                   "MessageGoStoptoConsole",
                   "MessageOK", "MessageYesNo", "MessageGoStop"):
        if display.startswith(prefix + ":"):
            display = display.split(":", 1)[-1].strip()
            break
    is_console = kind in _CONSOLE_MESSAGE_KINDS
    wait_pattern = str(params.get("wait_pattern") or "")
    cmd = {
        "kind": KIND_MESSAGE,
        "name": display or name,
        "transport": "serial",
        "dialog_style": style,
        # forward map stores `confirm_message or name` in params.message
        # - a message equal to the row name means the dialog text was
        # empty (round-trips back to "")
        "confirm_message": ("" if str(params.get("message") or "")
                            in (display, name)
                            else str(params.get("message") or "")),
        # Console-domain operator dialog: WAIT the expected console
        # message before the operator is notified
        "wait_enabled": bool(is_console or wait_pattern),
        "expect_pass": wait_pattern,
        "expect_pass_is_regex": bool(
            params.get("wait_is_regex", False)),
        "wait_timeout": float(params.get("wait_timeout") or 10.0),
        "send_enabled": style != DIALOG_OK,
        "capture_enabled": False,
        "retries": int(marker.get("retries", 0) or 0),
    }
    # M83/C8: the answer payloads belong to the *toConsole kinds only.
    if is_console:
        cmd["send_yes"] = str(params.get("send_yes") or "y")
        cmd["send_no"] = str(params.get("send_no") or "n")
        if kind == "MessageOKtoConsole":
            cmd["send_ok"] = str(params.get("send_ok")
                                 if params.get("send_ok") is not None
                                 else DEFAULT_MESSAGE_SEND_OK)
    if style == DIALOG_OK:
        cmd["timeout"] = 0.0 if not is_console else \
            float(params.get("message_timeout_s") or 4.0)
    else:
        cmd["timeout"] = float(params.get("message_timeout_s") or 4.0)
        if is_console:
            cmd["send"] = f"{cmd['send_yes']} / {cmd['send_no']}"
    return cmd


def _console_command_from_marker(marker: dict) -> dict:
    """One console MESSAGE_CHECK FctStep marker -> ConsoleCommand dict.

    The exact inverse of the ConsoleCommand -> FctStep mapping in
    :func:`build_fct_steps` - used ONLY when no matching existing
    console command exists (the existing rows are always preferred so
    the reverse sync can never overwrite the console parameters)."""
    params = dict(marker.get("params") or {})
    name = str(marker.get("name", ""))
    base = name[:-len(" (wait)")] if name.endswith(" (wait)") else name
    kind = str(params.get("kind", "send"))
    cmd = {
        "kind": kind if kind in (KIND_WAIT, KIND_SEND, KIND_CAPTURE)
        else KIND_SEND,
        "name": base,
        "transport": "serial",
        "wait_enabled": bool(params.get("wait_enabled", False)),
        "send_enabled": bool(params.get("send_enabled", False)),
        "capture_enabled": bool(params.get("capture_enabled", False)),
        "send": str(params.get("send", "")),
        "capture_is_expected": bool(params.get("capture_is_expected",
                                               False)),
        "capture_end_line": str(params.get("capture_end_line", "")),
        "case_sensitive": bool(params.get("case_sensitive", True)),
        "confirm_enabled": bool(params.get("confirm_enabled", False)),
        "confirm_message": str(params.get("confirm_message", "")),
        "parse_summary": bool(params.get("parse_summary", False)),
        "fat_item": str(params.get("fat_item", "") or ""),
        "wait_timeout": float(params.get("wait_timeout", 10.0) or 10.0),
        "send_timeout": float(params.get("send_timeout", 4.0) or 4.0),
        "timeout": float(params.get("capture_timeout", 6.0) or 6.0),
        "retries": int(marker.get("retries", 0) or 0),
    }
    if cmd["capture_is_expected"]:
        # forward: positive=expect_fail(field), negative=capture_forbid
        cmd["expect_fail"] = str(params.get("expect_pass_re", ""))
        cmd["expect_fail_is_regex"] = bool(
            params.get("expect_pass_is_regex", False))
        cmd["capture_forbid"] = str(params.get("expect_fail_re", ""))
    else:
        cmd["expect_fail"] = str(params.get("expect_fail_re", ""))
        cmd["expect_fail_is_regex"] = bool(
            params.get("expect_fail_is_regex", False))
    if cmd["wait_enabled"]:
        # the pre-send wait pattern (wait-only rows carry it twice)
        cmd["expect_pass"] = str(params.get("wait_pattern")
                                 or params.get("expect_pass_re") or "")
        cmd["expect_pass_is_regex"] = bool(
            params.get("expect_pass_is_regex", False))
    return cmd


def cases_to_console_commands(cases: list) -> list:
    """Reverse sync (user direction 2026-10-14, refined 2026-10-14):
    the CURRENT FCT Test Cases rows -> ConsoleCommand dicts.

    ONLY two things sync from the page:

    * the step ORDER (each console row is identified by its marker
      name; a Wait->Send pair arrives as ``X (wait)`` + ``X`` and is
      merged back into one command);
    * the message rows (MessageOK / MessageYesNo / MessageGoStop -
      the syncable standard operator steps).

    The console Wait / Send / Capture / SFTP / Host PARAMETERS are
    NEVER rebuilt from the coarse page row - they come from the
    existing commands (see :func:`overlay_console_commands`), or,
    for a brand-new row with no existing counterpart, losslessly
    from the full FctStep marker travelling in ``op_params``.

    Args:
        cases: the page's ``fct_test_cases`` list (op_params carried).

    Returns:
        A list of plain command dicts (``ConsoleCommand``-shaped).
    """
    commands: list = []
    pending_wait: tuple | None = None   # (base name, wait fields)

    def flush_wait() -> None:
        nonlocal pending_wait
        if pending_wait is not None:
            base, fields = pending_wait
            cmd = {"kind": KIND_WAIT, "name": base, "transport": "serial",
                   "wait_enabled": True, "send_enabled": False,
                   "capture_enabled": False, "send": "",
                   "capture_is_expected": True, "capture_end_line": "",
                   "case_sensitive": fields.get("case_sensitive", True),
                   "confirm_enabled": False, "confirm_message": "",
                   "parse_summary": False,
                   "fat_item": "",
                   "wait_timeout": fields.get("timeout", 10.0),
                   "send_timeout": 4.0, "timeout": 6.0, "retries": 0,
                   "expect_pass": fields.get("expect_pass", ""),
                   "expect_pass_is_regex":
                       fields.get("expect_pass_is_regex", False)}
            commands.append(cmd)
            pending_wait = None

    for case in (cases or []):
        kind = str((case or {}).get("kind", ""))
        marker = _case_marker(case)
        params = dict(marker.get("params") or {})
        if params.get("teardown"):
            continue            # post_rf teardown rows (Shutdown DUT,
                                # Stop iperf3, FCT done): the section
                                # keeps owning them - never re-sync into
                                # test_commands
        if params.get("fct_serial_push") is not None:
            continue            # M27 P9: serial asset deploy is owned by
                                # console.serial_deploy - never re-sync
                                # into test_commands (single owner)
        if params.get("fct_serial_transfer") is not None:
            continue            # M46: Push/Pull rows are their own
                                # test_commands owner - never re-sync
        if kind in _CASE_MESSAGE_STYLES:
            flush_wait()
            commands.append(_message_command_from_case(case))
            continue
        if kind in ("WIFI", "Bluetooth"):
            continue                    # dialog-side sections
        if not marker:
            continue                    # rows without markers
        if params.get("fct_host_cmd") is not None:
            # host CLI row (EXTERNAL_TOOL): the command runs on the
            # TEST PC, not on the DUT
            flush_wait()
            host = dict(params["fct_host_cmd"])
            commands.append({
                "kind": KIND_HOST, "name": str(marker.get("name", "")),
                "transport": "serial", "wait_enabled": False,
                "send_enabled": True, "capture_enabled": False,
                "send": "", "retries": int(marker.get("retries", 0) or 0),
                "timeout": float(marker.get("timeout_s", 30.0) or 30.0),
                "host_cmd": str(host.get("cmd", "")),
                "host_cmd_windows": str(host.get("cmd_windows", "")),
                "cwd": str(host.get("cwd", "") or "")})
            continue
        if params.get("action") in (KIND_SFTP_PUT, KIND_SFTP_GET):
            flush_wait()
            commands.append({
                "kind": params["action"],
                "name": str(marker.get("name", "")),
                "transport": "ssh", "wait_enabled": False,
                "send_enabled": False, "capture_enabled": False,
                "send": "", "retries": int(marker.get("retries", 0) or 0),
                "timeout": 6.0,
                "send_timeout": float(marker.get("timeout_s", 20.0) or 20.0),
                "local": str(params.get("local", "")),
                "remote": str(params.get("remote", ""))})
            continue
        # M160: console Wait / Send / Capture rows are Console.serial /
        # Console.ssh; every other category is not a console command.
        if str(marker.get("category") or "") != CATEGORY_CONSOLE:
            continue
        if str(marker.get("type") or "") not in ("serial", "ssh"):
            continue
        # console Wait / Send / Capture row
        name = str(marker.get("name", ""))
        base = name[:-len(" (wait)")] if name.endswith(" (wait)") else name
        if (name.endswith(" (wait)")
                and not bool(params.get("send_enabled", False))):
            # pre-send WaitFor of a Wait->Send pair: stash it; merged
            # into the main row when the very next console row is its
            # base (the forward map always emits the pair adjacently)
            flush_wait()
            pending_wait = (base, {
                "expect_pass": str(params.get("expect_pass_re", "")),
                "expect_pass_is_regex": bool(
                    params.get("expect_pass_is_regex", False)),
                "case_sensitive": bool(params.get("case_sensitive", True)),
                "timeout": float(params.get("wait_timeout",
                                            marker.get("timeout_s", 10.0))
                                 or 10.0)})
            continue
        if (pending_wait is not None and pending_wait[0] == base):
            # main row of the pending Wait->Send pair: merge - the wait
            # PATTERN comes from the pre-wait marker (the main marker's
            # expect_pass_is_regex is the capture's regex flag)
            fields = pending_wait[1]
            pending_wait = None
            cmd = _console_command_from_marker(marker)
            if cmd.get("wait_enabled"):
                cmd["expect_pass"] = fields["expect_pass"]
                cmd["expect_pass_is_regex"] = fields[
                    "expect_pass_is_regex"]
            commands.append(cmd)
            continue
        flush_wait()
        commands.append(_console_command_from_marker(marker))
    flush_wait()
    return commands


def overlay_console_commands(yaml_text: str, cases: list) -> str:
    """Reverse sync, part 2: rebuild ``console.test_commands`` from the
    live FCT Test Cases rows WITHOUT touching the console parameters
    (user direction 2026-10-14: the sync carries the step ORDER and the
    message rows only).

    * every page console row keeps the EXISTING command of the same
      name verbatim (wait patterns, send payloads, capture windows,
      SFTP paths - nothing is regenerated); a page console row with
      no existing counterpart is section-generated (teardown rows from
      `post_rf_commands`) and is skipped - the section keeps owning it;
    * message rows are fully synced (added / updated / removed);
    * existing console commands the page does not show are kept at
      the end (never silently dropped);
    * every other section (Wi-Fi / Bluetooth / setup) stays as-is.

    Returns:
        The updated ``fct_test_config_yaml`` text.
    """
    import yaml as _yaml
    node: dict = {}
    if str(yaml_text or "").strip():
        try:
            node = _yaml.safe_load(yaml_text) or {}
        except _yaml.YAMLError:
            node = {}
    cfg = dict(node.get("fct_test_config") or {})
    console = dict(cfg.get("console") or {})
    existing = list(console.get("test_commands") or [])
    mapped = cases_to_console_commands(cases)

    # M27 P9: the page now carries an EXPLICIT "Confirm: <name>" dialog
    # for a console command whose legacy ``confirm_enabled`` was
    # normalized.  That explicit dialog is the single owner, so the
    # console command's confirm_enabled flag (and its now-redundant send
    # payload - the dialog sends the answer) is dropped on the keep.
    confirm_names = {
        str(cmd.get("name", ""))[len("Confirm: "):]
        for cmd in mapped
        if str(cmd.get("kind", "")) == KIND_MESSAGE
        and str(cmd.get("name", "")).startswith("Confirm: ")
    }

    def _normalize_kept(cmd: dict) -> dict:
        kept = dict(cmd)
        name = str(kept.get("name", ""))
        if name in confirm_names and kept.get("confirm_enabled"):
            kept["confirm_enabled"] = False
            # the operator answer now travels in the explicit dialog
            # step (send_yes/send_no) - never also on this console row
            kept["send_enabled"] = False
            kept.pop("send", None)
        return kept

    # console/sftp/host commands keyed by name (first unused wins)
    pool: dict = {}
    for cmd in existing:
        pool.setdefault(str(cmd.get("name", "")), []).append(cmd)
    used: set = set()

    def take(key: str) -> dict | None:
        for cmd in pool.get(key, ()):    # noqa: B905 - identity order
            cmd_id = id(cmd)
            if cmd_id not in used:
                used.add(cmd_id)
                return cmd
        return None

    out: list = []
    for cmd in mapped:
        if str(cmd.get("kind", "")) == KIND_MESSAGE:
            out.append(cmd)              # messages fully sync
            continue
        kept = take(str(cmd.get("name", "")))
        if kept is not None:
            out.append(_normalize_kept(kept))
        # a console row with NO existing counterpart is generated by a
        # config section (the teardown rows from `post_rf_commands`) or
        # is unknown - NEVER invent a row:
        # the section keeps owning it (the old guessing-by-name rebuild
        # is what flattened them into duplicated test_commands)
    # console rows the page does not show survive at the end
    for cmd in existing:
        if str(cmd.get("kind", "")) != KIND_MESSAGE and id(cmd) not in used:
            out.append(_normalize_kept(cmd))
    console["test_commands"] = out
    cfg["console"] = console
    node["fct_test_config"] = cfg
    return _yaml.safe_dump(node, sort_keys=False, allow_unicode=True)


def _capture_expected_unexpected(c: dict) -> tuple:
    """Legacy capture fields -> the m30 unified pair.

    A dict that already carries the m30 fields (even empty) is returned
    as-is so the round-trip is idempotent.  A legacy dict (no
    ``capture_expected`` / ``capture_unexpected`` keys) migrates the old
    ``capture_is_expected`` / ``expect_fail`` / ``capture_forbid`` trio:
    ``capture_is_expected=True`` + ``expect_fail=X`` -> ``capture_expected``
    = X; ``capture_is_expected=False`` + ``expect_fail=X`` ->
    ``capture_unexpected`` = X."""
    if "capture_expected" in c or "capture_unexpected" in c:
        return (str(c.get("capture_expected", "") or ""),
                str(c.get("capture_unexpected", "") or ""))
    exp = ""
    unexp = ""
    is_expected = bool(c.get("capture_is_expected", False))
    fail = str(c.get("expect_fail", "") or "")
    forbid = str(c.get("capture_forbid", "") or "")
    if fail:
        if is_expected:
            exp = fail
        else:
            unexp = fail
    if forbid:
        unexp = (unexp + "\n" + forbid) if unexp else forbid
    return exp, unexp


@dataclass
class ConsoleCommand:
    """One console test step (model v2): a Wait / Send / Capture
    primitive, or an SSH file-transfer row (sftp_put/sftp_get)."""

    kind: str = "send"              # wait | send | capture | sftp_put |
                                    # sftp_get | message
    name: str = ""
    #: M83: the console channel this row runs on (``ser1``..``ser4`` |
    #: ``ssh1``).  Emitted verbatim into ``step.channel`` - the builder
    #: NEVER substitutes a default, and an empty value is a build ERROR.
    channel: str = ""
    transport: str = "serial"       # serial | ssh
    wait_enabled: bool = False      # Wait stage on/off
    send_enabled: bool = True       # Send stage on/off
    capture_enabled: bool = False   # Capture stage on/off
    send: str = ""                  # command line(s), \n separated; {{var}} rendered
    expect_pass: str = ""           # WaitFor pattern (exact default or regex)
    expect_fail: str = ""           # Capture pattern (exact default or regex)
    expect_pass_is_regex: bool = False   # False = exact substring match
    expect_fail_is_regex: bool = False
    case_sensitive: bool = True         # False = ignore case (PASS = pass)
    capture_is_expected: bool = False   # Capture: True = found=PASS, False = found=FAIL
    capture_end_line: str = ""          # end-of-range marker
    capture_forbid: str = ""            # optional negative keyword even when
                                        # expecting a positive (legacy migrate)
    confirm_enabled: bool = False       # operator MessageYesNo stage between
                                        # Wait and Send (interactive DUT
                                        # prompts, e.g. fat.py questions)
    confirm_message: str = ""           # dialog text ("" -> use step name)
    dialog_style: str = DIALOG_YESNO    # kind == "message": ok | yesno |
                                        # gostop - which operator dialog
                                        # the row pops (MessageOK/YesNo/GoStop)
    send_yes: str = "y"             # kind == "message" (yesno / gostop):
                                    # payload sent to the DUT console when
                                    # the operator answers Yes / GO
                                    # (user direction 2026-10-14)
    send_no: str = "n"              # payload sent on No / STOP
    timeout: float = 6.0            # capture timeout (overall judgement window)
    wait_timeout: float = 10.0      # wait-for-message timeout
    send_timeout: float = 4.0       # send command timeout
    retries: int = 0                # extra attempts on ANY fail (incl. timeout)
    extract: str = ""               # "name=regex" lines; group 1 -> variables
    action: str = ""                # sftp_put | sftp_get (transport=ssh rows)
    local: str = ""                 # sftp local path (Host PC)
    remote: str = ""                # sftp remote path (DUT)
    parse_summary: bool = False     # capture row parses a fat.py-style
                                    # Summary table into per-item report
                                    # rows (one report row per test line)
    fat_item: str = ""              # M238: fat.py Summary item name(s),
                                    # comma separated, that THIS row
                                    # reports.  On the row that runs the
                                    # suite it also picks one item out of
                                    # the table; on the rows that follow
                                    # (empty send) it reads the run-scoped
                                    # cache and sends nothing.
    host_cmd: str = ""              # kind == "host": command run ON THE
                                    # HOST PC (test station shell)
    host_cmd_windows: str = ""      # Windows (cmd.exe) command line —
                                    # m30: Console_cli is WINDOWS ONLY,
                                    # this field is the primary source
                                    # (host_cmd kept for legacy reads)
    cwd: str = ""                   # kind == host (M83/C6): working
                                    # directory of the host command. Empty
                                    # = the executable's own directory; a
                                    # relative path is relative to it.
    enabled: bool = True            # False = skip this row (deployment
                                    # toggle: e.g. SSH/iPerf off while the
                                    # bench network is being re-worked)
                                    # kind == "op": the case enable flag
    # m30 unified Capture: output MUST contain `capture_expected` and
    # MUST NOT contain `capture_unexpected`.  Both empty = no assertion.
    # `expect_fail` / `capture_is_expected` stay readable for legacy load.
    capture_expected: str = ""      # output must contain this (exact)
    capture_unexpected: str = ""    # output must NOT contain this (exact)
    # kind == "op" (standard operation) — one merged-table row:
    op_kind: str = ""               # original case kind ("op" / legacy
                                    # "Delay", "MessageOK", ...) so the
                                    # fct_sequence_cases_yaml round-trip
                                    # stays lossless
    op_params: dict = None          # op parameters (type / instruments /
                                    # fixture / power / flash / dio_*)
    op_wait_ms: int = 100           # case wait_ms (op rows)
    op_timeout_ms: int = 5000       # case timeout_ms (op rows)
    rf_subtest: str = ""            # kind == wifi_test|bt_test (m30b):
                                    # scan|ping|iperf|rssi|pair|tone —
                                    # the Wi-Fi/BT sub-test this reference
                                    # row expands to at its sequence
                                    # position (empty for non-RF rows)
    flash_gui_path: str = ""        # kind == flash_gui (m33): TRANSIENT
                                    # value resolved from the Equipment
                                    # "Flash Tool Path" at build / run time
                                    # (M83/C12: never saved into a row)
    flash_gui_message: str = DEFAULT_FLASH_GUI_MESSAGE
                                    # legacy prompt key (read only; merged
                                    # into flash_gui_prompt on edit - C12)
    flash_gui_prompt: str = ""      # kind == flash_gui (M64/C12): the ONE
                                    # operator prompt key (empty = DEFAULT)
    wait_ms: int = 1000             # kind == delay (M35): fixed wait in
                                    # milliseconds; the step timeout bounds
                                    # the maximum execution time
    serial_baud: int = 0            # kind == serial_put|serial_pull (M46):
                                    # 0 = use the Console Serial baudrate,
                                    # otherwise one Tera Term table rate
    # M83/C8: the console payload of a MessageOKtoConsole row. Free text
    # (default "ok"); an empty value means "send nothing". Only the
    # *toConsole kinds ever write it - plain kinds never touch a console.
    send_ok: str = DEFAULT_MESSAGE_SEND_OK
    # M83: the login step TYPE is retired - these fields stay readable so
    # a legacy row loads and is REPORTED (never silently converted).
    login_prompt: str = "login:"    # wait for this prompt, then user
    login_user: str = "root"        # user name sent after the prompt
    login_password: str = ""        # password sent after the pass prompt
    shell_prompt: str = "#"         # PASS only when this prompt is seen
    # M50: per-step owned parameters (thresholds / tool / count / tone
    # segment ...) and the runtime references to the Equipment node.
    # ``refs`` maps a field key -> dotted path; ``overrides`` maps the
    # same key -> a literal that wins over the reference.
    step_params: dict = None        # step-owned tuning values (m50)
    refs: dict = None               # field key -> equipment reference
    overrides: dict = None          # field key -> literal override

    def to_dict(self) -> dict:
        d = {"kind": self.kind, "name": self.name,
             "channel": str(self.channel or ""),
             "transport": self.transport,
             "enabled": bool(self.enabled),
             "wait_enabled": self.wait_enabled,
             "send_enabled": self.send_enabled,
             "capture_enabled": self.capture_enabled,
             "send": self.send,
             "expect_pass": self.expect_pass,
             "expect_fail": self.expect_fail,
             "expect_pass_is_regex": self.expect_pass_is_regex,
             "expect_fail_is_regex": self.expect_fail_is_regex,
             "case_sensitive": self.case_sensitive,
             "capture_is_expected": self.capture_is_expected,
             "capture_end_line": self.capture_end_line,
             "capture_forbid": self.capture_forbid,
             "confirm_enabled": self.confirm_enabled,
             "confirm_message": self.confirm_message,
             "dialog_style": self.dialog_style,
             "timeout": float(self.timeout),
             "wait_timeout": float(self.wait_timeout),
             "send_timeout": float(self.send_timeout),
             "retries": int(self.retries),
             "extract": self.extract, "action": self.action,
             "local": self.local, "remote": self.remote,
             "parse_summary": bool(self.parse_summary),
             "fat_item": str(self.fat_item or ""),
             "host_cmd": self.host_cmd,
             "host_cmd_windows": self.host_cmd_windows,
             "capture_expected": self.capture_expected,
             "capture_unexpected": self.capture_unexpected,
             "rf_subtest": self.rf_subtest,
             # M83/C12: flash_gui_path / flash_gui_message are NOT
             # serialised (the path comes from Equipment, the message
             # was merged into flash_gui_prompt)
             "flash_gui_prompt": self.flash_gui_prompt,
             "wait_ms": int(self.wait_ms),
             "serial_baud": int(self.serial_baud or 0),
             "login_prompt": str(self.login_prompt or ""),
             "login_user": str(self.login_user or ""),
             "login_password": str(self.login_password or ""),
             "shell_prompt": str(self.shell_prompt or "")}
        # M83/C8: the answer payloads belong to the *toConsole Message
        # kinds only.  A plain Message kind never writes to a console, so
        # serialising send_yes / send_no for it would make every reload
        # look like a legacy row (and emit a false warning).
        is_msg = self.kind == KIND_MESSAGE
        is_console_msg = is_msg and bool(self.wait_enabled)
        if not is_msg or is_console_msg:
            d["send_yes"] = self.send_yes
            d["send_no"] = self.send_no
        if is_console_msg and str(self.dialog_style or "") == DIALOG_OK:
            d["send_ok"] = str(self.send_ok or "")
        # M83/C6: the CLI working directory travels only when it is set -
        # an empty value keeps the historic "process CWD" behaviour.
        if str(self.cwd or "").strip():
            d["cwd"] = str(self.cwd)
        if self.step_params:
            d["step_params"] = dict(self.step_params)
        if self.refs:
            d["refs"] = dict(self.refs)
        if self.overrides:
            d["overrides"] = dict(self.overrides)
        if self.kind == KIND_OP:
            d["op_kind"] = self.op_kind or "op"
            d["op_params"] = (dict(self.op_params)
                              if self.op_params else None)
            # M83/C9: op_wait_ms / op_timeout_ms are dead fields - a new
            # save never emits them (a legacy file keeps them for the
            # load-time warning only).
        return d

    @staticmethod
    def _from_dict_v2(c: dict) -> "ConsoleCommand":
        """Build a ConsoleCommand, migrating the legacy single-window
        model (send + expect_pass/expect_fail judged together) to the
        Wait -> Send -> Capture pipeline.

        Legacy semantics: expect_pass = positive keyword expected AFTER
        send; expect_fail = negative keyword (fail wins). New rows carry
        explicit wait_enabled/send_enabled/capture_enabled flags.
        """
        legacy = not any(k in c for k in
                         ("wait_enabled", "send_enabled", "capture_enabled"))
        # M45d: a pre-rename row carries the old Type label in step_type
        # and no kind - fold it back onto the internal action value
        kind = str(c.get("kind", "") or "")
        if not kind:
            kind = _LEGACY_SFTP_KINDS.get(str(c.get("step_type", "")),
                                          "send")
        send = str(c.get("send", ""))
        old_pass = str(c.get("expect_pass", ""))
        old_fail = str(c.get("expect_fail", ""))

        if kind == KIND_OP:
            # merged-table standard-operation row (m30): it round-trips
            # through fct_sequence_cases_yaml, never test_commands, but
            # the row still travels as a ConsoleCommand inside the panel.
            return ConsoleCommand(
                kind=KIND_OP, name=str(c.get("name", "")),
                channel=str(c.get("channel", "") or ""),
                transport=str(c.get("transport", "serial")),
                enabled=bool(c.get("enabled", True)),
                op_kind=str(c.get("op_kind", "") or "op"),
                op_params=(dict(c.get("op_params"))
                           if c.get("op_params") else None),
                op_wait_ms=int(c.get("op_wait_ms", 100) or 100),
                op_timeout_ms=int(c.get("op_timeout_ms", 5000) or 5000))

        exp, unexp = _capture_expected_unexpected(c)

        if not legacy:
            return ConsoleCommand(
                kind=kind, name=str(c.get("name", "")),
                channel=str(c.get("channel", "") or ""),
                transport=str(c.get("transport", "serial")),
                enabled=bool(c.get("enabled", True)),
                wait_enabled=bool(c.get("wait_enabled", False)),
                send_enabled=bool(c.get("send_enabled", True)),
                capture_enabled=bool(c.get("capture_enabled", False)),
                send=send, expect_pass=old_pass, expect_fail=old_fail,
                expect_pass_is_regex=bool(c.get("expect_pass_is_regex", False)),
                expect_fail_is_regex=bool(c.get("expect_fail_is_regex", False)),
                case_sensitive=bool(c.get("case_sensitive", True)),
                capture_is_expected=bool(c.get("capture_is_expected", False)),
                capture_end_line=str(c.get("capture_end_line", "")),
                capture_forbid=str(c.get("capture_forbid", "")),
                confirm_enabled=bool(c.get("confirm_enabled", False)),
                confirm_message=str(c.get("confirm_message", "")),
                dialog_style=str(c.get("dialog_style",
                                       DIALOG_YESNO) or DIALOG_YESNO),
                send_yes=str(c.get("send_yes", "y")),
                send_no=str(c.get("send_no", "n")),
                timeout=float(c.get("timeout", 6.0)),
                wait_timeout=float(c.get("wait_timeout", 10.0)),
                send_timeout=float(c.get("send_timeout", 4.0)),
                retries=int(c.get("retries", 0) or 0),
                extract=str(c.get("extract", "")),
                action=str(c.get("action", "")),
                local=str(c.get("local", "")),
                remote=str(c.get("remote", "")),
                parse_summary=bool(c.get("parse_summary", False)),
                fat_item=str(c.get("fat_item", "") or ""),
                host_cmd=str(c.get("host_cmd", "")),
                host_cmd_windows=str(c.get("host_cmd_windows", "")),
                cwd=str(c.get("cwd", "") or ""),
                capture_expected=exp, capture_unexpected=unexp,
                rf_subtest=str(c.get("rf_subtest", "")),
                flash_gui_path=str(c.get("flash_gui_path", "")),
                flash_gui_message=str(
                    c.get("flash_gui_message", DEFAULT_FLASH_GUI_MESSAGE)
                    or DEFAULT_FLASH_GUI_MESSAGE),
                flash_gui_prompt=str(c.get("flash_gui_prompt", "")),
                wait_ms=int(c.get("wait_ms", 1000) or 0),
                serial_baud=int(c.get("serial_baud", 0) or 0),
                send_ok=(str(c["send_ok"]) if "send_ok" in c
                         else DEFAULT_MESSAGE_SEND_OK),
                login_prompt=str(c.get("login_prompt", "login:") or ""),
                login_user=str(c.get("login_user", "root") or ""),
                login_password=str(c.get("login_password", "") or ""),
                shell_prompt=str(c.get("shell_prompt", "#") or ""),
                step_params=(dict(c.get("step_params"))
                             if isinstance(c.get("step_params"), dict)
                             else None),
                refs=(dict(c.get("refs"))
                      if isinstance(c.get("refs"), dict) else None),
                overrides=(dict(c.get("overrides"))
                           if isinstance(c.get("overrides"), dict) else None))

        # ---- legacy migration ----
        if kind == KIND_MESSAGE:
            # message rows are new-model only (no legacy shape existed):
            # a flagless dict still restores the dialog style
            return ConsoleCommand(
                kind=KIND_MESSAGE, name=str(c.get("name", "")),
                channel=str(c.get("channel", "") or ""),
                transport=str(c.get("transport", "serial")),
                wait_enabled=False, send_enabled=False,
                capture_enabled=False,
                confirm_message=str(c.get("confirm_message", "")),
                dialog_style=str(c.get("dialog_style",
                                       DIALOG_YESNO) or DIALOG_YESNO),
                send_yes=str(c.get("send_yes", "y")),
                send_no=str(c.get("send_no", "n")),
                timeout=float(c.get("timeout", 6.0)),
                retries=int(c.get("retries", 0) or 0),
                capture_expected=exp, capture_unexpected=unexp)
        if kind == "wait":
            return ConsoleCommand(
                kind="wait", name=str(c.get("name", "")),
                channel=str(c.get("channel", "") or ""),
                transport=str(c.get("transport", "serial")),
                wait_enabled=True, send_enabled=False, capture_enabled=False,
                send="", expect_pass=old_pass, expect_fail="",
                expect_pass_is_regex=bool(c.get("expect_pass_is_regex", False)),
                expect_fail_is_regex=bool(c.get("expect_fail_is_regex", False)),
                case_sensitive=bool(c.get("case_sensitive", True)),
                timeout=float(c.get("timeout", 6.0)),
                wait_timeout=float(c.get("timeout", 10.0)),
                send_timeout=float(c.get("send_timeout", 4.0)),
                retries=int(c.get("retries", 0) or 0),
                capture_expected=exp, capture_unexpected=unexp)
        # send/capture: the old expect_pass becomes the Capture positive
        # keyword; old expect_fail becomes capture_forbid (or the main
        # negative pattern when no positive exists).
        capture_enabled = bool(old_pass or old_fail)
        if old_pass:
            main_pattern, is_expected, forbid = old_pass, True, old_fail
            cexp, cunexp = old_pass, old_fail
        else:
            main_pattern, is_expected, forbid = old_fail, False, ""
            cexp, cunexp = "", old_fail
        return ConsoleCommand(
            kind=kind, name=str(c.get("name", "")),
            channel=str(c.get("channel", "") or ""),
            transport=str(c.get("transport", "serial")),
            wait_enabled=False,
            send_enabled=bool(send) or kind == "send",
            capture_enabled=capture_enabled,
            send=send, expect_pass="", expect_fail=main_pattern,
            expect_pass_is_regex=bool(c.get("expect_pass_is_regex", False)),
            expect_fail_is_regex=bool(c.get("expect_fail_is_regex", False)),
            case_sensitive=bool(c.get("case_sensitive", True)),
            capture_is_expected=is_expected,
            capture_end_line="", capture_forbid=forbid,
            timeout=float(c.get("timeout", 6.0)),
            wait_timeout=float(c.get("wait_timeout", 10.0)),
            send_timeout=float(c.get("send_timeout", 4.0)),
            retries=int(c.get("retries", 0) or 0),
            extract=str(c.get("extract", "")),
            action=str(c.get("action", "")),
            local=str(c.get("local", "")),
            remote=str(c.get("remote", "")),
            serial_baud=int(c.get("serial_baud", 0) or 0),
            cwd=str(c.get("cwd", "") or ""),
            capture_expected=cexp, capture_unexpected=cunexp)


# ---------------------------------------------------------------------------
# m30 merged-table Type label <-> backing mapping
# ---------------------------------------------------------------------------
def step_type_label(cmd: "ConsoleCommand") -> str:
    """One of the 20 Type labels for a merged FCT test step row."""
    kind = str(getattr(cmd, "kind", ""))
    if kind == KIND_OP:
        return STEP_TYPE_OPERATION
    if kind == KIND_DELAY:
        return STEP_TYPE_DELAY
    if kind in (KIND_WIFI_TEST, KIND_BT_TEST):
        return _RF_SUBTEST_LABELS.get(kind, {}).get(
            str(getattr(cmd, "rf_subtest", "") or ""), "")
    if kind == KIND_SFTP_PUT:
        return STEP_TYPE_SFTP_PUT
    if kind == KIND_SFTP_GET:
        return STEP_TYPE_SFTP_GET
    if kind == KIND_SERIAL_PUT:
        return STEP_TYPE_SERIAL_PUT
    if kind == KIND_SERIAL_PULL:
        return STEP_TYPE_SERIAL_PULL
    if kind == KIND_FLASH_GUI:
        return STEP_TYPE_FLASH_GUI
    if kind == KIND_HOST:
        return STEP_TYPE_CONSOLE_CLI
    if kind == KIND_MESSAGE:
        return STEP_TYPE_MESSAGE
    # wait | send | capture interact rows
    return (STEP_TYPE_CONSOLE_SSH
            if str(getattr(cmd, "transport", "") or "") == "ssh"
            else STEP_TYPE_CONSOLE_SERIAL)


def normalize_step_type_label(label: str) -> str:
    """Fold a legacy Type label onto the current one (M45d).

    ``SFTP_put`` / ``SFTP_get`` were renamed to ``SSH SFTP: Push file to
    DUT`` / ``SSH SFTP: Pull file from DUT``; a YAML saved by an older
    build still names the old label and must keep working."""
    text = str(label or "")
    return LEGACY_STEP_TYPE_ALIASES.get(text, text)


def console_command_for_label(label: str,
                              name: str = "") -> "ConsoleCommand":
    """The default ConsoleCommand backing one of the 20 Type labels."""
    label = normalize_step_type_label(label)
    if label == STEP_TYPE_OPERATION:
        return ConsoleCommand(kind=KIND_OP, name=name or "New Operation",
                              wait_enabled=False, send_enabled=False,
                              capture_enabled=False, op_kind="op",
                              op_params=None, op_wait_ms=100,
                              op_timeout_ms=5000)
    if label == STEP_TYPE_DELAY:
        return ConsoleCommand(kind=KIND_DELAY, name=name or "Delay",
                              wait_enabled=False, send_enabled=False,
                              capture_enabled=False, wait_ms=1000,
                              timeout=0.0)
    if label == STEP_TYPE_SERIAL_PUT:
        return ConsoleCommand(kind=KIND_SERIAL_PUT, name=name or label,
                              transport="serial", wait_enabled=False,
                              send_enabled=False, capture_enabled=False,
                              local="", remote="/root/", serial_baud=0,
                              timeout=600.0)
    if label == STEP_TYPE_SERIAL_PULL:
        return ConsoleCommand(kind=KIND_SERIAL_PULL, name=name or label,
                              transport="serial", wait_enabled=False,
                              send_enabled=False, capture_enabled=False,
                              local="", remote="/root/", serial_baud=0,
                              timeout=600.0)
    if label in _RF_SUBTEST_TITLES:
        kind, subtest = rf_subtest_for_label(label)
        return ConsoleCommand(kind=kind, name=name or _RF_SUBTEST_TITLES[label],
                              rf_subtest=subtest, wait_enabled=False,
                              send_enabled=False, capture_enabled=False)
    if label == STEP_TYPE_CONSOLE_SSH:
        # M83/C5: a NEW SSH row defaults to a 30 s send/capture timeout
        # (serial keeps 6 s) because the network may still be coming up.
        return ConsoleCommand(kind="send", name=name or "",
                              transport="ssh", wait_enabled=False,
                              send_enabled=True, capture_enabled=False,
                              timeout=30.0)
    if label == STEP_TYPE_SFTP_PUT:
        return ConsoleCommand(kind=KIND_SFTP_PUT, name=name or "",
                              transport="ssh", wait_enabled=False,
                              send_enabled=True, capture_enabled=False,
                              send_timeout=30.0)
    if label == STEP_TYPE_SFTP_GET:
        return ConsoleCommand(kind=KIND_SFTP_GET, name=name or "",
                              transport="ssh", wait_enabled=False,
                              send_enabled=True, capture_enabled=False,
                              send_timeout=30.0)
    if label == STEP_TYPE_FLASH_GUI:
        return ConsoleCommand(kind=KIND_FLASH_GUI,
                              name=name or STEP_TYPE_FLASH_GUI,
                              wait_enabled=False, send_enabled=False,
                              capture_enabled=False,
                              flash_gui_path="",
                              flash_gui_message=DEFAULT_FLASH_GUI_MESSAGE)
    if label == STEP_TYPE_CONSOLE_CLI:
        return ConsoleCommand(kind=KIND_HOST, name=name or "",
                              transport="serial", wait_enabled=False,
                              send_enabled=True, capture_enabled=False,
                              host_cmd_windows="", host_cmd="")
    if label == STEP_TYPE_CONSOLE_SERIAL:
        return ConsoleCommand(kind="send", name=name or "",
                              transport="serial", wait_enabled=False,
                              send_enabled=True, capture_enabled=False)
    if label == STEP_TYPE_MESSAGE:
        cmd = ConsoleCommand(
            kind=KIND_MESSAGE, name=name or "", transport="serial",
            dialog_style=DIALOG_GOSTOP, wait_enabled=False,
            wait_timeout=0.0,
            send_enabled=True, capture_enabled=False,
            confirm_enabled=False, retries=0,
            timeout=4.0)
        if cmd.send_enabled:
            cmd.send = f"{cmd.send_yes} / {cmd.send_no}"
        return cmd


def default_assets_dir(project: str = "", tenant_base: str = "",
                       bundled_assets: str = "assets") -> tuple:
    """Browse default for the Push step: ``(path, hint)``.

    Priority (v2/C3): the project's own ``<work>/<PROJECT>/assets``
    folder, then the bundled master template (``_internal/assets`` in a
    frozen build).  ``hint`` is a human message when no project folder
    exists.
    """
    import os

    from .assets_config import default_tenant_base
    project = str(project or "").strip()
    if project:
        base = str(tenant_base or default_tenant_base())
        candidate = os.path.normpath(
            os.path.join(base, project, "assets"))
        if os.path.isdir(candidate):
            return candidate, ""
        hint = (f"project assets folder not found ({candidate}) - "
                "choose a folder manually or use the bundled template")
        if os.path.isdir(bundled_assets):
            return os.path.normpath(bundled_assets), hint
        return candidate, hint
    if os.path.isdir(bundled_assets):
        return os.path.normpath(bundled_assets), ""
    return "", "no assets template found - choose a folder manually"


@dataclass
class ConsoleCfg:
    """Host PC console settings + command rows (M36: no master switch -
    the channel rows are the single source of truth).  The serial COM
    port is runtime-only and is never loaded from / written to YAML."""
    port: str = ""                  # legacy in-memory field, never serialized
    baudrate: int = 115200
    newline: str = "lf"             # lf | crlf (send line ending)
    inter_cmd_delay_ms: int = 100   # settle time between command rows
    ssh_host: str = ""              # DUT SSH endpoint for ssh/sftp rows
    ssh_username: str = "root"
    test_commands: list = field(default_factory=list)    # [ConsoleCommand]
    # teardown rows run AFTER the Wi-Fi/BT RF sections (e.g. DUT
    # 'shutdown now', stopping a host-side iperf3 server) - the DUT
    # must stay up while any RF sub-test can still run
    post_rf_commands: list = field(default_factory=list)  # [ConsoleCommand]
    # SFTP Put sub-module paths (M42: the whole-folder deploy switch was
    # retired - asset transfer is a per-step SFTP Put row)
    scripts_local_dir: str = ""     # Host source folder (rel to yaml/pkg)
    scripts_remote_dir: str = "/root"   # DUT target directory
    # M29 pull path (DUT -> Host): the DUT result folder is fetched back
    # into the local destination folder (SshFctChannel.get_dir).  Plain
    # paths only - the SSH password NEVER lands here (credential layer).
    pull_remote_dir: str = ""       # DUT source directory (e.g. /tmp/results)
    pull_local_dir: str = ""        # Host destination directory
    # Serial asset provisioning (no SSH needed): right after the console
    # login, push the listed files to a freshly flashed DUT that has none
    # of them; an archive entry may add "unzip": target dir.  Local paths
    # resolve relative to the project folder.
    serial_deploy: bool = False
    serial_deploy_files: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "baudrate": int(self.baudrate),
            "newline": self.newline,
            "inter_cmd_delay_ms": int(self.inter_cmd_delay_ms),
            "ssh_host": self.ssh_host, "ssh_username": self.ssh_username,
            "scripts_local_dir": self.scripts_local_dir,
            "scripts_remote_dir": self.scripts_remote_dir,
            "pull_remote_dir": self.pull_remote_dir,
            "pull_local_dir": self.pull_local_dir,
            "serial_deploy": bool(self.serial_deploy),
            "serial_deploy_files": [dict(f) for f in self.serial_deploy_files],
            "test_commands": [c.to_dict() for c in self.test_commands],
            "post_rf_commands": [c.to_dict()
                                 for c in self.post_rf_commands],
        }


@dataclass
class WifiCfg:
    """Wi-Fi FCT split into independently enabled sub-tests.

    Topology: the DUT advertises the RF endpoint (Wi-Fi AP / hotspot);
    the Host PC is the initiator.

    * Scan/RSSI test  - host scans the DUT SSID and reads RSSI; works on
      BOTH Linux and bare-metal/RTOS DUTs (firmware auto-broadcasts after
      power-up on bare metal).
    * Connect & Ping  - host associates to the DUT AP (SSID + password)
      and pings; PASS as soon as >=1 reply is received. Linux DUT only.
    * iPerf throughput- host is the iperf SERVER, DUT the client; PASS at
      or above ``iperf_min_mbps``; iperf2/iperf3 selectable. Linux only.

    ``interface`` / ``driver_load_cmd`` are base parameters (the driver
    load is a BSP deliverable; MTK only sends the editable command over
    the console). Each sub-test carries its own timeout (default 15 s).

    M36: no master ``enabled`` switch - the sub-test flags (scan / ping /
    iperf) are the single source of truth; a legacy YAML ``enabled`` key
    is ignored on load."""
    # base parameters
    interface: str = "mlan0"
    driver_load_cmd: str = ""
    # 1) scan / RSSI (both DUT kinds); M36: opt-in like every other
    # sub-test (the retired master switch used to keep it inert)
    scan_enabled: bool = False
    # Hotspot AP the station-mode DUT joins (factory router OR phone
    # hotspot): {{ssid}} / {{password}} in console rows. Deployment
    # variables - never hard-coded in code / DUT scripts.
    ap_ssid: str = ""
    ap_password: str = ""
    ap_ip: str = ""                 # hotspot/AP gateway IP for the ping
                                    # stages; empty = auto-detect
    host_ip: str = ""               # Host PC IPv4 for ping/SFTP/iperf;
                                    # empty = auto-detect at run time
    # Host-side radio threshold: a weak host adapter / AP association is
    # a station (ERROR) problem, never a DUT FAIL.
    host_rssi_min: int = -70
    rssi_min: int = -70              # legacy alias of host_rssi_min
    scan_timeout: float = 15.0
    scan_via: str = "dut_console"   # host | dut_console (station-mode DUT)
    # M66: DUT IP for the Host -> DUT reachability gate of the DUT-console
    # verdict (empty = skip the reachability check)
    dut_ip: str = ""
    # M49b: second host-side scan target - the DUT's own SoftAP broadcast
    # SSID plus its own threshold (both targets are reported separately)
    dut_ssid: str = ""
    dut_rssi_min: int = -60
    # 2) connect & ping (Linux only): 3 stages - Host->AP, DUT->AP, DUT->Host
    ping_enabled: bool = False
    ping_count: int = 20
    ping_timeout: float = 15.0
    # 3) iperf throughput (Linux only; host server / DUT client)
    iperf_enabled: bool = False
    iperf_tool: str = "iperf3"      # iperf2 | iperf3
    iperf_min_mbps: float = 10.0
    iperf_server_ip: str = ""       # host PC IP; empty = auto-detect
    iperf_duration: int = 10
    iperf_timeout: float = 15.0

    def to_dict(self) -> dict:
        return {
            "interface": self.interface,
            "driver_load_cmd": self.driver_load_cmd,
            "scan_enabled": self.scan_enabled,
            "ap_ssid": self.ap_ssid,
            "ap_password": self.ap_password,
            "ap_ip": self.ap_ip,
            "host_ip": self.host_ip,
            "host_rssi_min": int(self.host_rssi_min),
            "rssi_min": int(self.host_rssi_min),
            "scan_timeout": float(self.scan_timeout),
            "scan_via": self.scan_via,
            "dut_ip": self.dut_ip,
            "dut_ssid": self.dut_ssid,
            "dut_rssi_min": int(self.dut_rssi_min),
            "ping_enabled": self.ping_enabled,
            "ping_count": int(self.ping_count),
            "ping_timeout": float(self.ping_timeout),
            "iperf_enabled": self.iperf_enabled,
            "iperf_tool": self.iperf_tool,
            "iperf_min_mbps": float(self.iperf_min_mbps),
            "iperf_server_ip": self.iperf_server_ip,
            "iperf_duration": int(self.iperf_duration),
            "iperf_timeout": float(self.iperf_timeout),
        }

    @property
    def any_enabled(self) -> bool:
        """True when at least one sub-test is switched on (M36: replaces
        the retired master switch)."""
        return bool(self.scan_enabled or self.ping_enabled
                    or self.iperf_enabled)


@dataclass
class BluetoothCfg:
    """Bluetooth FCT split into independently enabled sub-tests.

    Topology: the Host PC is the A2DP SOURCE / initiator, the DUT is the
    sink / advertiser.

    * RSSI test         - host inquiry discovers the DUT by name and
      reads RSSI; works on BOTH Linux and bare-metal/RTOS DUTs.
    * Pair-Connect test - host pairs and connects to the DUT. Linux
      only; optional ``l2ping_count`` (0 = off) proves the data path both
      ways.
    * Tone/Music test   - host routes audio to the DUT A2DP sink and
      plays a test tone; operator GUI confirm. Linux only.

    Each sub-test carries its own timeout (default 15 s).

    M36: no master ``enabled`` switch - rssi / pair / tone flags are the
    single source of truth; a legacy YAML ``enabled`` key is ignored."""
    # 1) RSSI / discovery (both DUT kinds); M36: opt-in, like the other
    # sub-tests (the retired master switch used to keep it inert)
    rssi_enabled: bool = False
    expected_name: str = ""
    scan_retries: int = 3          # extra inquiry rounds if the DUT is missed
    # Host inquiry threshold (station radio quality = ERROR) and the
    # DUT telemetry threshold (DUT link quality = FAIL).
    host_rssi_min: int = -70
    rssi_min: int = -70              # legacy alias of host_rssi_min
    dut_rssi_min: int = -60
    rssi_timeout: float = 15.0
    # 2) pair & connect (Linux only); optional inline DUT-side pairing
    # command(s) - <param:host_name> / <param:host_addr> are rendered at
    # build time from the Host BT identity (empty = built-in Host path)
    pair_enabled: bool = False
    pair_timeout: float = 15.0
    l2ping_count: int = 4           # optional L2CAP data-path proof, 0=off
    pair_command: str = ""        # inline DUT-side pairing command(s), one per
                                  # line or pipe-joined; <param:host_name> /
                                  # <param:host_addr> are rendered at build time
    # 3) tone / music over A2DP (Linux only; host source -> DUT sink)
    # M45: Start/End replace Play-Duration; no Timeout and no automatic
    # operator confirm (the user adds their own Message row).
    tone_enabled: bool = False
    test_tone: str = "resources/tones/tone_1khz_6s.wav"
    tone_start_s: float = 0.0
    tone_end_s: float = 0.0      # 0 = whole file (resolved from the wav)

    def to_dict(self) -> dict:
        return {
            "rssi_enabled": self.rssi_enabled,
            "expected_name": self.expected_name,
            "scan_retries": int(self.scan_retries),
            "host_rssi_min": int(self.host_rssi_min),
            "rssi_min": int(self.host_rssi_min),
            "dut_rssi_min": int(self.dut_rssi_min),
            "rssi_timeout": float(self.rssi_timeout),
            "pair_enabled": self.pair_enabled,
            "pair_timeout": float(self.pair_timeout),
            "l2ping_count": int(self.l2ping_count),
            "pair_command": self.pair_command,
            "tone_enabled": self.tone_enabled,
            "test_tone": self.test_tone,
            "tone_start_s": float(self.tone_start_s),
            "tone_end_s": float(self.tone_end_s),
        }

    @property
    def any_enabled(self) -> bool:
        """True when at least one sub-test is switched on (M36: replaces
        the retired master switch)."""
        return bool(self.rssi_enabled or self.pair_enabled
                    or self.tone_enabled)


@dataclass
class FctSetupCfg:
    """FCT fixture/power wrapper around the generated test body.

    Unlike ICT, FCT needs NO DAQ. The DUT is powered either by the rack
    PSU (Power On/Off operations) or by a wall adapter / USB cable the
    operator connects when prompted (MessageGoStop). The ATE fixture,
    when used, is driven through the U2355A DIO resource.
    """

    power_mode: str = POWER_MANUAL     # psu | manual | none
    use_fixture: bool = False
    manual_on_message: str = DEFAULT_MANUAL_ON_MSG
    manual_off_message: str = DEFAULT_MANUAL_OFF_MSG

    def to_dict(self) -> dict:
        return {
            "power_mode": self.power_mode,
            "use_fixture": bool(self.use_fixture),
            "manual_on_message": self.manual_on_message,
            "manual_off_message": self.manual_off_message,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FctSetupCfg":
        data = data or {}
        return cls(
            power_mode=str(data.get("power_mode", POWER_MANUAL)),
            use_fixture=bool(data.get("use_fixture", False)),
            manual_on_message=str(
                data.get("manual_on_message", DEFAULT_MANUAL_ON_MSG)),
            manual_off_message=str(
                data.get("manual_off_message", DEFAULT_MANUAL_OFF_MSG)),
        )

    def validate(self) -> list:
        errors: list = []
        if self.power_mode not in FCT_POWER_MODES:
            errors.append(f"setup.power_mode must be one of "
                          f"{FCT_POWER_MODES}")
        if self.power_mode == POWER_MANUAL and not \
                self.manual_on_message.strip():
            errors.append("setup.manual_on_message must not be empty "
                          "for manual power mode")
        return errors


@dataclass
class FctTestConfig:
    """The whole `fct_test_config:` node (block 07 three tabs)."""

    dut_type: str = "linux"              # bare_metal | linux
    console: ConsoleCfg = field(default_factory=ConsoleCfg)
    wifi: WifiCfg = field(default_factory=WifiCfg)
    bluetooth: BluetoothCfg = field(default_factory=BluetoothCfg)
    setup: FctSetupCfg = field(default_factory=FctSetupCfg)

    # ------------------------------------------------------------ YAML IO
    def to_dict(self) -> dict:
        return {
            "dut_type": self.dut_type,
            "console": self.console.to_dict(),
            "wifi": self.wifi.to_dict(),
            "bluetooth": self.bluetooth.to_dict(),
            "setup": self.setup.to_dict(),
        }

    def to_yaml_node(self) -> dict:
        return {"fct_test_config": self.to_dict()}

    @classmethod
    def from_dict(cls, data: dict) -> "FctTestConfig":
        """Tolerant restore (missing keys keep defaults)."""
        data = data or {}
        console = data.get("console") or {}
        wifi = data.get("wifi") or {}
        bt = data.get("bluetooth") or {}
        bw = wifi.get("bandwidth") or {}
        # ---- legacy single-mode migration ------------------------------
        wmode = wifi.get("mode")          # rssi_only | full_stack | None
        legacy_ssid = str(wifi.get("ssid", ""))
        bmode = bt.get("mode")            # rssi_only | pair_connect | a2dp_sink
        # M36: legacy ``enabled`` master keys under console/wifi/bluetooth
        # are IGNORED - the configured fields / sub-test flags win.
        wifi_cfg = WifiCfg(
            interface=str(wifi.get("interface", "mlan0")),
            driver_load_cmd=str(wifi.get("driver_load_cmd", "")),
            scan_enabled=bool(wifi.get(
                "scan_enabled",
                wmode in ("rssi_only", "full_stack"))),
            ap_ssid=str(wifi.get("ap_ssid",
                                 wifi.get("scan_ssid", legacy_ssid))),
            ap_password=str(wifi.get("ap_password",
                                     wifi.get("password", ""))),
            ap_ip=str(wifi.get("ap_ip", "")),
            host_ip=str(wifi.get("host_ip", "") or wifi.get(
                "iperf_server_ip", "")),
            host_rssi_min=int(wifi.get(
                "host_rssi_min", wifi.get("rssi_min", -70))),
            rssi_min=int(wifi.get("rssi_min", -70)),
            scan_timeout=float(wifi.get("scan_timeout",
                                       DEFAULT_RF_TIMEOUT)),
            scan_via=str(wifi.get("scan_via", "dut_console")),
            dut_ip=str(wifi.get("dut_ip", "")),
            dut_ssid=str(wifi.get("dut_ssid", "")),
            dut_rssi_min=int(wifi.get("dut_rssi_min", -60)),
            ping_enabled=bool(wifi.get(
                "ping_enabled", wmode == "full_stack")),
            ping_count=int(wifi.get("ping_count", 20)),
            ping_timeout=float(wifi.get("ping_timeout",
                                       DEFAULT_RF_TIMEOUT)),
            iperf_enabled=bool(wifi.get(
                "iperf_enabled", bool(bw.get("enabled", False)))),
            iperf_tool=str(wifi.get("iperf_tool",
                                   bw.get("tool", "iperf3"))),
            iperf_min_mbps=float(wifi.get(
                "iperf_min_mbps", bw.get("min_mbps", 10.0))),
            iperf_server_ip=str(wifi.get(
                "iperf_server_ip", bw.get("server_ip", ""))),
            iperf_duration=int(wifi.get(
                "iperf_duration", bw.get("duration", 10))),
            iperf_timeout=float(wifi.get("iperf_timeout",
                                        DEFAULT_RF_TIMEOUT)),
        )
        bt_cfg = BluetoothCfg(
            rssi_enabled=bool(bt.get(
                "rssi_enabled",
                bmode in ("rssi_only", "pair_connect",
                          "a2dp_sink"))),
            expected_name=str(bt.get("expected_name", "")),
            scan_retries=int(bt.get("scan_retries", 3) or 0),
            host_rssi_min=int(bt.get(
                "host_rssi_min", bt.get("rssi_min", -70))),
            rssi_min=int(bt.get("rssi_min", -70)),
            dut_rssi_min=int(bt.get("dut_rssi_min", -60)),
            rssi_timeout=float(bt.get("rssi_timeout",
                                     DEFAULT_RF_TIMEOUT)),
            pair_enabled=bool(bt.get(
                "pair_enabled", bmode == "pair_connect")),
            pair_timeout=float(bt.get("pair_timeout",
                                     DEFAULT_RF_TIMEOUT)),
            l2ping_count=int(bt.get("l2ping_count", 4) or 0),
            pair_command=str(bt.get("pair_command", "")),
            tone_enabled=bool(bt.get(
                "tone_enabled", bmode == "a2dp_sink")),
            # M45: ``audio_confirm`` / ``tone_timeout`` are retired - a
            # legacy YAML carrying them loads fine (keys ignored, never
            # re-emitted); ``tone_duration_s`` maps to tone_end_s.
            test_tone=str(bt.get(
                "test_tone", "resources/tones/tone_1khz_6s.wav")),
            tone_start_s=float(bt.get("tone_start_s", 0) or 0),
            tone_end_s=float(bt.get("tone_end_s",
                                    bt.get("tone_duration_s", 0)) or 0),
        )
        return cls(
            dut_type=str(data.get("dut_type", "linux")),
            console=ConsoleCfg(
                baudrate=int(console.get("baudrate", 115200)),
                newline=str(console.get("newline", "lf")),
                inter_cmd_delay_ms=int(console.get("inter_cmd_delay_ms", 100)),
                ssh_host=str(console.get("ssh_host", "")),
                ssh_username=str(console.get("ssh_username", "root")),
                scripts_local_dir=str(
                    console.get("scripts_local_dir", "")),
                scripts_remote_dir=str(
                    console.get("scripts_remote_dir", "/root")),
                pull_remote_dir=str(console.get("pull_remote_dir", "")),
                pull_local_dir=str(console.get("pull_local_dir", "")),
                serial_deploy=bool(console.get("serial_deploy", False)),
                serial_deploy_files=[
                    dict(f) for f in
                    (console.get("serial_deploy_files") or [])],
                test_commands=[
                    ConsoleCommand._from_dict_v2(c)
                    for c in (console.get("test_commands") or [])],
                post_rf_commands=[
                    ConsoleCommand._from_dict_v2(c)
                    for c in (console.get("post_rf_commands") or [])],
            ),
            wifi=wifi_cfg,
            bluetooth=bt_cfg,
            setup=FctSetupCfg.from_dict(data.get("setup")),
        )

    # ---------------------------------------------------------- validation
    def validate(self, channel_keys: list | None = None) -> list:
        """Returns a list of error strings (empty = valid).

        M36: there are no master enable switches.  The console section is
        active when it holds an endpoint / rows (the COM port is runtime
        state and is never a config field), and each RF module is active
        when at least one of its sub-tests is switched on.

        M83: ``channel_keys`` is the set of channels ADDED on the Console
        panel; every console row must name one (empty = ERROR, no default).
        """
        errors: list = []
        c, w, b = self.console, self.wifi, self.bluetooth
        rows = list(c.test_commands) + list(c.post_rf_commands)
        errors.extend(channel_problems(rows, channel_keys))
        # M83: the login row type is retired - report it, never convert /
        # drop it (the operator replaces it with Console_serial rows).
        for cmd in rows:
            if str(getattr(cmd, "kind", "")) == RETIRED_CONSOLE_LOGIN_KIND:
                name = str(getattr(cmd, "name", "")
                           or RETIRED_CONSOLE_LOGIN_TYPE)
                errors.append(retired_console_login_message(name))
        console_active = bool(c.port.strip() or c.ssh_host.strip()
                              or rows)
        if self.dut_type not in ("bare_metal", "linux"):
            errors.append("dut_type must be bare_metal|linux")
        if console_active:
            # only rows that really talk to the DUT over the serial line
            # need a runtime endpoint; it is checked by the Work Flow page
            # before Run, never by a YAML field.
            # M41: the baudrate combo is editable (Tera Term style) -
            # any positive integer is accepted, the table only seeds it
            try:
                baud_ok = int(c.baudrate) > 0
            except (TypeError, ValueError):
                baud_ok = False
            if not baud_ok:
                errors.append("console.baudrate must be a positive integer")
            if (self.dut_type == "bare_metal" and c.ssh_host.strip()):
                # no OS -> no shell -> no SSH
                errors.append("bare_metal DUT: ssh_host requires "
                              "a Linux shell - remove it")
            if self.dut_type == "bare_metal":
                # Bare metal/RTOS still interacts over SERIAL
                # (Wait->Send->Capture, e.g. a Button/LED prompt answered
                # with yes/no), but SSH and SFTP do not exist without an OS.
                for cmd in c.test_commands:
                    if cmd.transport == "ssh":
                        errors.append(
                            f"bare_metal DUT: command '{cmd.name}' uses SSH "
                            "- serial console is the only transport")
                    if cmd.kind in ("sftp_put", "sftp_get"):
                        errors.append(
                            f"bare_metal DUT: command '{cmd.name}' uses "
                            f"{cmd.kind} - SFTP requires a Linux shell")
                    if cmd.kind in (KIND_SERIAL_PUT, KIND_SERIAL_PULL):
                        errors.append(
                            f"bare_metal DUT: command '{cmd.name}' uses "
                            f"{cmd.kind} - serial file transfer requires "
                            "a Linux shell")
            # host CLI rows (both command lists): the command is
            # mandatory; it runs on the test PC, not on the DUT
            for cmd in list(c.test_commands) + list(c.post_rf_commands):
                if cmd.kind == KIND_HOST and not cmd.host_cmd.strip():
                    errors.append(
                        f"host CLI row '{cmd.name}': host_cmd must not "
                        "be empty")
                if cmd.kind in (KIND_SERIAL_PUT, KIND_SERIAL_PULL):
                    if not str(cmd.remote or "").strip():
                        errors.append(
                            f"serial transfer row '{cmd.name}': the DUT "
                            "path must not be empty")
                    if cmd.kind == KIND_SERIAL_PUT \
                            and not str(cmd.local or "").strip():
                        errors.append(
                            f"serial transfer row '{cmd.name}': the local "
                            "source path must not be empty")
                    # W3-1: a pull always lands in ONE file - a directory
                    # there fails with a misleading Permission denied
                    local_value = str(cmd.local or "").strip()
                    if cmd.kind == KIND_SERIAL_PULL and local_value:
                        import os
                        if os.path.isdir(local_value):
                            errors.append(
                                f"serial transfer row '{cmd.name}': "
                                "the pull target must be a file, not a "
                                f"directory: {local_value}")
        if w.any_enabled:
            if w.scan_via not in WIFI_SCAN_VIA:
                errors.append(f"wifi.scan_via must be one of "
                              f"{WIFI_SCAN_VIA}")
            if w.scan_enabled and not w.ap_ssid.strip():
                errors.append("wifi scan: ap_ssid (hotspot SSID) must not "
                              "be empty")
            if w.scan_timeout < 1 or w.ping_timeout < 1 \
                    or w.iperf_timeout < 1:
                errors.append("wifi timeouts must be >= 1 s")
            if w.ping_enabled:
                if self.dut_type == "bare_metal":
                    errors.append("bare_metal DUT: Wi-Fi ping needs a "
                                  "Linux stack - disable it")
                elif int(w.ping_count) < 1:
                    errors.append("wifi ping: ping_count must be >= 1")
            if w.iperf_enabled:
                if self.dut_type == "bare_metal":
                    errors.append("bare_metal DUT: iperf needs a Linux "
                                  "stack - disable it")
                elif w.iperf_tool not in BW_TOOLS:
                    errors.append(f"wifi iperf: tool must be one of "
                                  f"{BW_TOOLS}")
                elif float(w.iperf_min_mbps) <= 0:
                    errors.append("wifi iperf: iperf_min_mbps must be > 0")
        if b.any_enabled:
            if b.rssi_timeout < 1 or b.pair_timeout < 1:
                errors.append("bluetooth timeouts must be >= 1 s")
            if b.tone_enabled:
                if not b.test_tone.strip():
                    errors.append("bluetooth tone: wav file must not be "
                                  "empty")
                if b.tone_end_s > 0 and b.tone_start_s > b.tone_end_s:
                    errors.append("bluetooth tone: Start must be <= End")
            if b.rssi_enabled and not b.expected_name.strip():
                errors.append("bluetooth rssi: expected_name (DUT BT name) "
                              "must not be empty")
            if self.dut_type == "bare_metal":
                if b.pair_enabled:
                    errors.append("bare_metal DUT: BT pair/connect needs a "
                                  "Linux stack - disable it")
                if b.tone_enabled:
                    errors.append("bare_metal DUT: BT A2DP tone needs a "
                                  "Linux stack - disable it")
                if b.pair_enabled and b.l2ping_count > 0:
                    errors.append("bare_metal DUT: L2CAP ping runs on the "
                                  "DUT console - set l2ping_count to 0")
        errors.extend(self.setup.validate())
        return errors


# ---------------------------------------------------------------------------
# mapping to B4 FctStep markers (the runner executes THESE)
# ---------------------------------------------------------------------------
def _console_row_steps(cmd: ConsoleCommand, channel_key: str,
                       ssh_host: str = "", ssh_username: str = "root",
                       scripts_local_dir: str = "",
                       scripts_remote_dir: str = "",
                       pull_remote_dir: str = "",
                       pull_local_dir: str = "",
                       console_baud: int = 115200) -> list:
    """One ConsoleCommand row -> its ordered list[FctStep].

    Shared by ``console.test_commands`` (run BEFORE the RF sections)
    and ``console.post_rf_commands`` (run AFTER them).  Host CLI rows
    become EXTERNAL_TOOL steps executed on the HOST PC (see the
    ``fct_host_cmd`` branch in fct_exec).  SFTP rows carry their own
    ssh endpoint (``ssh_host`` / ``ssh_username``) and a dedicated ssh
    channel reference so the runner can bind an SshFctChannel.

    M41: an EMPTY SFTP row path falls back to the matching Console
    SFTP-submodule directory (step-level non-empty values win - the
    step's own value is the override).
    """
    steps: list = []
    if not getattr(cmd, "enabled", True):
        return steps                   # disabled row -> no steps
    # RF reference rows never produce steps through the console path:
    # they are expanded by build_fct_steps (post_rf reference rows are
    # invalid and simply vanish here defensively).
    if getattr(cmd, "kind", "") in (KIND_WIFI_TEST, KIND_BT_TEST):
        return steps
    # Host CLI rows: the command runs on the TEST PC, not on the DUT
    # (e.g. start/stop a local iperf3 server); PASS = exit code 0
    if cmd.kind == KIND_HOST:
        steps.append(FctStep(
            name=cmd.name or "Host CLI",
            category=CATEGORY_CONSOLE, type="cli", channel="",
            timeout_s=float(cmd.timeout or 30.0),
            retries=int(cmd.retries),
            params={"fct_host_cmd": {
                "cmd": cmd.host_cmd,
                "cmd_windows": cmd.host_cmd_windows,
                "cwd": str(cmd.cwd or "")}}))
        return steps
    # SFTP file-transfer rows: bound to an SSH channel (M27 P8), with
    # the console's ssh endpoint carried on the step (credential layer
    # supplies the password at run time - never the YAML).
    if cmd.kind in ("sftp_put", "sftp_get"):
        # M41: empty row paths fall back to the Console SFTP submodule
        # dirs (put: scripts_local_dir -> scripts_remote_dir, get:
        # pull_remote_dir -> pull_local_dir); a non-empty row value wins.
        if cmd.kind == "sftp_put":
            local = str(cmd.local or scripts_local_dir or "")
            remote = str(cmd.remote or scripts_remote_dir or "")
        else:
            local = str(cmd.local or pull_local_dir or "")
            remote = str(cmd.remote or pull_remote_dir or "")
        steps.append(FctStep(
            name=cmd.name or cmd.kind,
            category=CATEGORY_TRANSFER, type=cmd.kind, channel=cmd.channel,
            timeout_s=float(cmd.send_timeout),
            retries=int(cmd.retries),
            params={"fct_console": True, "kind": cmd.kind,
                    "action": cmd.kind,
                    "local": local, "remote": remote,
                    "ssh_host": ssh_host,
                    "ssh_username": ssh_username or "root"}))
        return steps
    # Flash_GUI row (M33): launch (or reuse) the third-party flash GUI
    # on the HOST PC, then take the operator Go / Stop answer as the
    # verdict (Go -> continue, Stop -> FAIL and stop the sequence).
    if cmd.kind == KIND_FLASH_GUI:
        steps.append(FctStep(
            name=cmd.name or "Flash_GUI",
            category=CATEGORY_EXTERNAL_GUI, type="flash", channel="",
            timeout_s=float(cmd.timeout or 30.0),
            retries=0,
            params={"style": DIALOG_GOSTOP,
                    "message": flash_gui_message(cmd),
                    "flash_gui_path": cmd.flash_gui_path,
                    "flash_gui_prompt": cmd.flash_gui_prompt}))
        return steps
    # Delay row (M35): a plain fixed wait - no console, no instrument.
    # The step timeout still bounds the maximum execution time.
    if cmd.kind == KIND_DELAY:
        steps.append(FctStep(
            name=cmd.name or "Delay",
            category=CATEGORY_OPERATION, type="delay", channel="",
            timeout_s=float(cmd.timeout or 0.0),
            retries=int(cmd.retries),
            params={"fct_delay_ms": max(0, int(cmd.wait_ms))}))
        return steps
    # M46: serial-console file transfer rows (Push / Pull).  The transfer
    # runs over the SAME console channel as every other serial step; the
    # optional row baudrate is negotiated and restored by the runner.
    if cmd.kind in (KIND_SERIAL_PUT, KIND_SERIAL_PULL):
        steps.append(FctStep(
            name=cmd.name or cmd.kind,
            category=CATEGORY_TRANSFER,
            type=("serial_put" if cmd.kind == KIND_SERIAL_PUT
                  else "serial_pull"),
            channel=cmd.channel,
            timeout_s=float(cmd.timeout or 600.0),
            retries=int(cmd.retries),
            params={"fct_serial_transfer": {
                "direction": ("push" if cmd.kind == KIND_SERIAL_PUT
                              else "pull"),
                "local": str(cmd.local or ""),
                "remote": str(cmd.remote or ""),
                "baud": int(cmd.serial_baud or 0),
                "console_baud": int(console_baud or 115200)}}))
        return steps
    # Console-domain operator-dialog rows (MessageOKtoConsole /
    # MessageYesNotoConsole / MessageGoStoptoConsole, user direction
    # 2026-10-18): the row WAITS the expected console message from the
    # bound DUT console, THEN notifies the operator.  M83/C8: the
    # six-kind label travels as ``message_kind`` - only the *toConsole
    # kinds write to the console; a plain kind never does.
    if cmd.kind == KIND_MESSAGE:
        message_kind = message_kind_for(cmd.dialog_style,
                                        bool(cmd.wait_enabled))
        style = str(cmd.dialog_style or DIALOG_YESNO)
        steps.append(FctStep(
            name=cmd.name or "Operator message",
            category=CATEGORY_MESSAGE,
            # these rows are Console-domain dialogs (console_dialog=True)
            type=style + "_console",
            channel=cmd.channel,
            timeout_s=float(cmd.wait_timeout or 10.0),
            retries=int(cmd.retries),
            params={"style": cmd.dialog_style or DIALOG_YESNO,
                    "message": cmd.confirm_message
                    or cmd.name or "Operator message",
                    "message_kind": message_kind,
                    "send_yes": cmd.send_yes or "y",
                    "send_no": cmd.send_no or "n",
                    "send_ok": str(cmd.send_ok or ""),
                    "message_timeout_s": float(cmd.timeout or 0.0),
                    "console_dialog": True,
                    "wait_pattern": str(cmd.expect_pass or ""),
                    "wait_timeout": float(cmd.wait_timeout or 10.0),
                    "wait_is_regex": bool(cmd.expect_pass_is_regex),
                    "case_sensitive": bool(cmd.case_sensitive)}))
        return steps
    # Map the three-stage model to the MESSAGE_CHECK executor.
    #   WaitFor (wait-only row) -> positive pattern, found=PASS
    #   Capture expected=yes  -> positive=want, negative=forbid
    #   Capture expected=no   -> negative=bad msg, End Line bounds
    is_wait_only = (cmd.wait_enabled and not cmd.send_enabled)
    if is_wait_only:
        pass_pat, neg_pat = cmd.expect_pass, ""
        pass_regex = cmd.expect_pass_is_regex
        neg_regex = False
        is_expected = True
        end_line = ""
    else:
        if cmd.capture_enabled and cmd.capture_is_expected:
            pass_pat, neg_pat = cmd.expect_fail, cmd.capture_forbid
        elif cmd.capture_enabled:
            pass_pat, neg_pat = "", cmd.expect_fail
        else:
            pass_pat, neg_pat = "", ""
        pass_regex = cmd.expect_fail_is_regex
        neg_regex = cmd.expect_fail_is_regex
        is_expected = (cmd.capture_is_expected
                       if cmd.capture_enabled else False)
        end_line = cmd.capture_end_line
    params: dict = {
        "fct_console": True,
        "kind": "wait" if is_wait_only else "send",
        "wait_enabled": cmd.wait_enabled,
        "send_enabled": cmd.send_enabled,
        "capture_enabled": cmd.capture_enabled,
        "wait_pattern": cmd.expect_pass,
        "wait_timeout": float(cmd.wait_timeout),
        "wait_is_regex": bool(cmd.expect_pass_is_regex),
        "send_timeout": float(cmd.send_timeout),
        "capture_timeout": float(cmd.timeout),
        "capture_end_line": end_line,
        "capture_is_expected": is_expected,
        "case_sensitive": cmd.case_sensitive,
        "confirm_message": str(cmd.confirm_message or ""),
        "expect_pass_re": pass_pat,
        "expect_fail_re": neg_pat,
        "expect_pass_is_regex": pass_regex,
        "expect_fail_is_regex": neg_regex,
        "parse_summary": bool(cmd.parse_summary),
        "fat_item": str(getattr(cmd, "fat_item", "") or ""),
    }
    base_name = cmd.name or cmd.send or "Console step"
    confirm = bool(getattr(cmd, "confirm_enabled", False))
    if confirm:
        # M27 P9: the answer ("y"/"n") travels in the explicit dialog
        # step, NOT also on this console row - exactly one sender.  The
        # serial send is cleared and the dialog's send_yes carries it.
        params["send_enabled"] = False
        params.pop("send", None)
    elif cmd.send_enabled and (cmd.send or cmd.kind == "send"):
        params["send"] = cmd.send
    # ONE step per console row (unified model 2026-10-28): the old
    # "(wait)" pre-step + main step split is gone; wait / send /
    # capture are stages of the SAME interact step, so the yaml, the
    # step editor and the Test Work Flow table all show one row.
    # M76/D5: a WAIT-ONLY row is bounded by wait_timeout (> 0), then
    # timeout, then 30 s - the send/capture stages keep `timeout`.
    step_timeout = float(cmd.timeout)
    if is_wait_only:
        wait_bound = float(cmd.wait_timeout or 0.0)
        step_timeout = (wait_bound if wait_bound > 0
                        else (float(cmd.timeout) or 30.0))
    steps.append(FctStep(
        name=base_name,
        category=CATEGORY_CONSOLE,
        type=("ssh" if str(getattr(cmd, "transport", "serial")) == "ssh"
              else "serial"),
        channel=cmd.channel,
        timeout_s=step_timeout, retries=int(cmd.retries),
        params=params))
    # An operator confirmation is an EXPLICIT dialog step placed right
    # after the row (model item 3: nothing pops implicitly any more).
    if confirm:
        steps.append(FctStep(
            name=f"Confirm: {base_name}",
            category=CATEGORY_MESSAGE, type="yesno_console", channel="",
            timeout_s=0.0,
            params={"style": DIALOG_YESNO, "console_dialog": True,
                    "message": str(cmd.confirm_message or base_name),
                    "wait_pattern": "", "wait_timeout": 0.0,
                    "send_yes": cmd.send_yes or cmd.send or "y",
                    "send_no": cmd.send_no or "n",
                    "message_timeout_s": float(cmd.timeout or 4.0)}))
    return steps


def _serial_deploy_step(c: "ConsoleCfg", channel_key: str) -> "FctStep":
    """Build the serial asset-deploy step (params.fct_serial_push) that
    runs right after the console login.  Files are the configured
    {local, remote, optional unzip} entries."""
    files: list = []
    for spec in c.serial_deploy_files:
        entry = {"local": str(spec.get("local", "")),
                 "remote": str(spec.get("remote", ""))}
        if spec.get("unzip"):
            entry["unzip"] = str(spec["unzip"])
        files.append(entry)
    return FctStep(
        name="Deploy test assets to DUT",
        category=CATEGORY_TRANSFER, type="serial_put",
        channel=channel_key, timeout_s=300.0,
        params={"fct_serial_push": {"files": files},
                # M215: marks a row derived from console.serial_deploy,
                # so a rebuild can tell it from a hand-authored push
                "deploy_source": "config"})


def _rf_driver_step(cfg: FctTestConfig, channel_key: str) -> "FctStep":
    """The one-time Wi-Fi/BT driver load (Linux only, editable command)."""
    return FctStep(
        name="Load RF drivers",
        category=CATEGORY_CONSOLE, type="serial", channel=channel_key,
        timeout_s=15.0,
        params={"fct_console": True,
                "send": cfg.wifi.driver_load_cmd.strip()})


def _wifi_subtest_steps(cfg: FctTestConfig, subtest: str,
                        channel_key: str) -> list:
    """One Wi-Fi sub-test (scan|ping|iperf) -> its list[FctStep].

    Returns [] when the module / sub-test is disabled or the sub-test is
    Linux-only on a bare-metal DUT."""
    w = cfg.wifi
    if subtest == "scan":
        if not w.scan_enabled:
            return []
        if not w.ap_ssid.strip():
            return []
        # M49b: host-side DUAL target - the AP and the DUT SoftAP - each
        # with its own threshold; the DUT target is omitted when the DUT
        # broadcast SSID is not configured.
        targets = [{"role": "AP", "ssid": w.ap_ssid.strip(),
                    "rssi_min": int(w.rssi_min)}]
        if w.dut_ssid.strip():
            targets.append({"role": "DUT", "ssid": w.dut_ssid.strip(),
                            "rssi_min": int(w.dut_rssi_min)})
        rf = {"mode": "rssi_only", "ssid": w.ap_ssid,
              "expected_ssid": w.ap_ssid,
              "rssi_min": int(w.rssi_min),
              "targets": targets,
              "interface": w.interface,
              # M66: Host -> DUT reachability gate of the DUT-side verdict
              "dut_ip": str(w.dut_ip or "")}
        if cfg.dut_type == "linux" and w.scan_via == "dut_console":
            return [FctStep(
                name="Wi-Fi Scan / RSSI (DUT console)",
                category=CATEGORY_WIFI, type="scan", channel=channel_key,
                timeout_s=float(w.scan_timeout),
                params={"tool_family": "wifi",
                        "rssi_via": "dut_console", "fct_rf": rf})]
        return [FctStep(
            name="Wi-Fi Scan / RSSI",
            category=CATEGORY_WIFI, type="scan", channel="",
            timeout_s=float(w.scan_timeout),
            params={"tool_family": "wifi", "fct_rf": rf})]
    if subtest == "ping":
        if not (w.ping_enabled and cfg.dut_type == "linux"):
            return []
        # 3 stages over the shared AP - the runner executes Host->AP,
        # DUT->AP, DUT->Host as independent verdicts
        return [FctStep(
            name="Wi-Fi Ping (Host->AP / DUT->AP / DUT->Host)",
            category=CATEGORY_WIFI, type="ping", channel="",
            timeout_s=float(w.ping_timeout),
            params={"tool_family": "wifi", "fct_rf": {
                "mode": "full_stack", "ssid": w.ap_ssid,
                "expected_ssid": w.ap_ssid,
                "password": w.ap_password,
                "ssid_password": w.ap_password,
                "ap_ip": w.ap_ip,
                "rssi_min": int(w.rssi_min),
                "ping_count": int(w.ping_count),
                "iperf3": False, "any_reply": True,
                "rf_timeout_s": float(w.ping_timeout)}})]
    if subtest == "iperf":
        if not (w.iperf_enabled and cfg.dut_type == "linux"):
            return []
        return [FctStep(
            name=f"Wi-Fi iPerf Throughput ({w.iperf_tool})",
            category=CATEGORY_WIFI, type="iperf", channel=channel_key,
            timeout_s=float(w.iperf_timeout),
            params={"tool_family": "wifi",
                    "fct_wifi_iperf": {
                        "tool": w.iperf_tool,
                        "server_ip": w.iperf_server_ip,
                        "min_mbps": float(w.iperf_min_mbps),
                        "duration": int(w.iperf_duration)}})]
    return []


def pair_command_text(command: str, host_name: str, host_addr: str) -> str:
    """Render the inline DUT-side pair command placeholders.

    ``<param:host_name>`` / ``<param:host_addr>`` are replaced with the
    Host PC BT identity at build time, so the operator never hard-codes
    them in the sequence (no I/O here)."""
    return (str(command)
            .replace("<param:host_name>", str(host_name))
            .replace("<param:host_addr>", str(host_addr)))


def _bt_subtest_steps(cfg: FctTestConfig, subtest: str,
                      channel_key: str) -> list:
    """One Bluetooth sub-test (rssi|pair|tone) -> its list[FctStep].

    ``pair`` carries the optional L2CAP data-path proof.  M72 #6: the
    former engine-generated BT piscan prologue is gone (no injected
    steps) - make the DUT discoverable with the user's own console row
    when the bench needs it."""
    b = cfg.bluetooth
    if subtest == "rssi":
        if not b.rssi_enabled:
            return []
        return [FctStep(
            name="Bluetooth RSSI",
            category=CATEGORY_BLUETOOTH, type="rssi", channel="",
            timeout_s=float(b.rssi_timeout),
            params={"tool_family": "bluetooth", "fct_rf": {
                "mode": "rssi_only",
                "expected_name": b.expected_name,
                "rssi_min": int(b.rssi_min),
                "rf_timeout_s": float(b.rssi_timeout)}})]
    if subtest == "pair":
        if not (b.pair_enabled and cfg.dut_type == "linux"):
            return []
        if b.pair_command:
            # Inline DUT Linux console command(s) drive the pair/connect
            # (DUT -> Host); the Host PC BT name + BD addr are rendered
            # into the <param:host_*> placeholders at build time.
            from mtkgui.engine import host_platform
            host_name, host_addr = host_platform.host_bt_identity()
            steps = [FctStep(
                name="Bluetooth Pair & Connect (DUT console)",
                category=CATEGORY_CONSOLE, type="serial",
                channel=channel_key, timeout_s=float(b.pair_timeout),
                params={"fct_console": True,
                        "send": pair_command_text(
                            b.pair_command, host_name, host_addr)})]
        else:
            steps = [FctStep(
                name="Bluetooth Pair & Connect",
                category=CATEGORY_BLUETOOTH, type="pair", channel="",
                timeout_s=float(b.pair_timeout),
                params={"tool_family": "bluetooth", "fct_rf": {
                    "mode": "pair_connect",
                    "expected_name": b.expected_name,
                    "rssi_min": int(b.rssi_min),
                    "rf_timeout_s": float(b.pair_timeout)}})]
        if b.l2ping_count > 0:
            steps.append(FctStep(
                name=f"BT L2CAP ping ({b.l2ping_count})",
                category=CATEGORY_BLUETOOTH, type="pair",
                channel=channel_key, timeout_s=float(b.pair_timeout),
                params={"tool_family": "bluetooth",
                        "fct_bt_l2ping": {
                            "count": int(b.l2ping_count)}}))
        return steps
    if subtest == "tone":
        if not (b.tone_enabled and cfg.dut_type == "linux"):
            return []
        # M45: no timeout (the Segment Start/End defines the playback and
        # the operator's own Message row confirms it) and no automatic
        # GUI_CONFIRM - the step publishes ONLY its playback config.
        return [FctStep(
            name="Bluetooth Tone / Music (A2DP)",
            category=CATEGORY_BLUETOOTH, type="tone", channel="",
            timeout_s=0.0,
            params={"tool_family": "bluetooth", "fct_rf": {
                "mode": "a2dp_sink",
                "expected_name": b.expected_name,
                "wav": b.test_tone,
                "tone_start_s": float(b.tone_start_s),
                "tone_end_s": float(b.tone_end_s)}})]
    return []


_PROLOGUE_WORDS = ("boot", "login", "password", "acquire", "root shell",
                   "shell prompt", "wait for prompt", "log in",
                   "prepare", "mkdir", "mount", "asset dir")


def _is_console_prologue(cmd) -> bool:
    """A login / boot / shell row that must run before asset deployment.

    M215: the deploy row used to anchor on a row whose NAME contained
    ``login``.  FRDM-IMX93 calls it "Acquire root shell", so the push
    silently disappeared.  Detection now looks at the row's meaning
    (wait for ``login:`` / password, acquire a shell), not one word.
    """
    kind = str(getattr(cmd, "kind", "") or "")
    if kind in (KIND_WIFI_TEST, KIND_BT_TEST):
        return False
    name = str(getattr(cmd, "name", "") or "").lower()
    expect = str(getattr(cmd, "expect_pass", "") or "").lower()
    if any(word in name for word in _PROLOGUE_WORDS):
        return True
    if "login:" in expect or "password:" in expect:
        return True
    return False


def _deploy_insert_index(commands: list, files: list | None = None) -> int:
    """Index BEFORE which the derived Deploy row belongs.

    First choice: right after the row that creates the deploy target
    directory (``mkdir -p /root/fct_assets`` in the FRDM plan).  That row
    exists because a fresh DUT has no folder to push into, so the push
    must follow it.  Otherwise: after the leading boot / login / shell
    prologue and before the first real test row.
    """
    import posixpath

    remote_dirs = set()
    for entry in files or []:
        remote = str((entry or {}).get("remote") or "").strip()
        parent = posixpath.dirname(remote)
        if parent and parent != "/":
            remote_dirs.add(parent)
    for index, cmd in enumerate(commands):
        send = str(getattr(cmd, "send", "") or "")
        if not send:
            continue
        if any(directory in send for directory in remote_dirs):
            return index + 1
    for index, cmd in enumerate(commands):
        if not _is_console_prologue(cmd):
            return index
    return len(commands)


def build_fct_steps(cfg: FctTestConfig,
                    channel_key: str = "ser1",
                    include_fallback: bool = True,
                    include_teardown: bool = True) -> list:
    """FctTestConfig -> ordered list[FctStep] for the work flow.

    * console login pairs + test commands: MESSAGE_CHECK steps bound
      to `channel_key`; per-step data travels in params
      (``fct_console_cmd`` with regex expects, ``send`` payload);
    * Wi-Fi / Bluetooth: EXTERNAL_TOOL steps carrying the sub-config
      in params (``tool_family`` + ``fct_rf``) — executed by the B5
      runner branch through the B4 rf_adapters.

    m30b: the merged Sequence table is the single ordered source.  An
    enabled Wi-Fi/BT sub-test with a ``wifi_test`` / ``bt_test``
    reference row expands AT that row's position; sub-tests with NO
    reference row still append after the console body exactly as before
    (old project files keep identical semantics)."""
    steps: list = []
    c = cfg.console
    is_linux = cfg.dut_type == "linux"
    driver_needed = bool(
        is_linux and (cfg.wifi.any_enabled or cfg.bluetooth.any_enabled)
        and cfg.wifi.driver_load_cmd.strip())
    expanded: set = set()         # (kind, rf_subtest) reference rows seen
    rf_prologue_done = False      # RF driver load emitted once
    # M215: one derived Deploy row per sequence - configured files only,
    # placed after the boot / login / shell prologue (never anchored on
    # the literal word "login" again).
    deploy_files = [f for f in (c.serial_deploy_files or []) if f]
    deploy_at = (_deploy_insert_index(c.test_commands, deploy_files)
                 if (c.serial_deploy and deploy_files) else None)
    deploy_done = False

    def _emit_rf(family: str, sub_steps: list) -> None:
        """Append RF sub-steps, emitting the one-time driver load before
        the first RF/BT step.

        M72 #6: NO engine-generated BT piscan step any more - the iron
        rule forbids injected steps.  Discoverability belongs to the
        user's own sequence (driver-load script or an explicit console
        row); see assets/templates/fct_linux.yaml."""
        nonlocal rf_prologue_done
        if not rf_prologue_done:
            rf_prologue_done = True
            if driver_needed:
                steps.append(_rf_driver_step(cfg, channel_key))
        steps.extend(sub_steps)

    # console steps: Wait->Send->Capture primitives (v2 model).  Both DUT
    # kinds use the SAME three-stage flow over serial; a bare-metal/RTOS
    # firmware can prompt and accept replies too (e.g. Button/LED: wait
    # for the prompt -> send yes/no -> capture the result).  The only
    # console difference is that a bare-metal DUT has no SSH/SFTP
    # transport; RF stays RSSI-only.  (M36: no master switch - the rows
    # themselves are the source of truth.)
    for index, cmd in enumerate(c.test_commands):
        if deploy_at is not None and not deploy_done and index == deploy_at:
            steps.append(_serial_deploy_step(c, channel_key))
            deploy_done = True
        kind = str(getattr(cmd, "kind", "") or "")
        if kind in (KIND_WIFI_TEST, KIND_BT_TEST):
            subtest = str(getattr(cmd, "rf_subtest", "") or "")
            family = "wifi" if kind == KIND_WIFI_TEST else "bluetooth"
            key = (kind, subtest)
            if subtest and key not in expanded:
                sub_steps = (_wifi_subtest_steps(cfg, subtest, channel_key)
                             if family == "wifi" else
                             _bt_subtest_steps(cfg, subtest, channel_key))
                if sub_steps:
                    expanded.add(key)
                    _emit_rf(family, sub_steps)
            continue
        steps.extend(_console_row_steps(
            cmd, channel_key, c.ssh_host, c.ssh_username,
            c.scripts_local_dir, c.scripts_remote_dir,
            c.pull_remote_dir, c.pull_local_dir, c.baudrate))
    # M215: deploy after the prologue / before the first real test row
    if deploy_at is not None and not deploy_done:
        steps.append(_serial_deploy_step(c, channel_key))
        deploy_done = True
    # Backward-compatible fallback: enabled RF sub-tests with NO reference
    # row still expand after the console body in the old fixed order.
    # M76/D1: the M50 emitter disables this block for its prefix builds
    # so the steps of one command row can be sliced exactly (an enabled
    # sub-test with no reference row would otherwise shift every slice).
    if include_fallback:
        for kind, subtests in ((KIND_WIFI_TEST, ("scan", "ping", "iperf")),
                               (KIND_BT_TEST, ("rssi", "pair", "tone"))):
            family = "wifi" if kind == KIND_WIFI_TEST else "bluetooth"
            for subtest in subtests:
                if (kind, subtest) in expanded:
                    continue
                sub_steps = (_wifi_subtest_steps(cfg, subtest, channel_key)
                             if family == "wifi" else
                             _bt_subtest_steps(cfg, subtest, channel_key))
                if sub_steps:
                    expanded.add((kind, subtest))
                    _emit_rf(family, sub_steps)
    # Post-RF teardown rows ('shutdown now', stopping the host-side
    # iperf3 server, ...) - appended AFTER the Wi-Fi/BT sections so the
    # DUT stays up while any RF sub-test can still run.  Each row is
    # tagged params.teardown=True so the runner executes it EVEN on an
    # abort (stop_if_failure) — teardown must never be skipped.
    if include_teardown:
        for cmd in c.post_rf_commands:
            for step in _console_row_steps(
                    cmd, channel_key, c.ssh_host, c.ssh_username,
                    c.scripts_local_dir, c.scripts_remote_dir,
                    c.pull_remote_dir, c.pull_local_dir, c.baudrate):
                step.params = dict(step.params or {})
                step.params["teardown"] = True
                steps.append(step)
    return steps



def unify_row_budgets(cases: list, log=None) -> list:
    """m118: the visible Timeout column is the ONE budget source.

    The Yaml Build Timeout column writes ``timeout_ms`` on the case row
    while the published step marker carries
    ``op_params.fct_step.timeout_s`` - and the marker wins at run time
    (``resolve_step_budget``), so an edit in the visible column used to
    lose silently.  A row with a positive ``timeout_ms`` writes that
    value into the marker when the marker is missing or disagrees by
    more than 10 %.

    Args:
        cases: Project-shape FCT case dicts (mutated in place; rows
               without an ``op_params.fct_step`` marker are left alone).
        log:   Optional ``(level, message)`` callable (the page's
               ``_tlog``); receives one INFO line per changed row.

    Returns:
        The same list (convenience for the call sites).
    """
    for case in cases or []:
        if not isinstance(case, dict):
            continue
        try:
            row_s = int(case.get("timeout_ms", 0) or 0) / 1000.0
        except (TypeError, ValueError):
            continue
        if row_s <= 0:
            continue
        op_params = case.get("op_params")
        if not isinstance(op_params, dict):
            continue
        marker = op_params.get("fct_step")
        if not isinstance(marker, dict):
            continue
        current = marker.get("timeout_s")
        try:
            current_s = (None if current in (None, "")
                         else float(current))
        except (TypeError, ValueError):
            current_s = None
        if current_s is not None and abs(current_s - row_s) <= row_s * 0.1:
            continue
        marker["timeout_s"] = row_s
        if callable(log):
            log("INFO", f"budget unified: {case.get('name', '')} "
                        f"{row_s:g}s (row timeout_ms wins)")
    return cases
