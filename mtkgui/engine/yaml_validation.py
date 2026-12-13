# -*- coding: utf-8 -*-
"""Project YAML validation on LOAD (M39, phase 1).

Owner direction 2026-10-30: validate when a project YAML is LOADED -
never silently keep runtime compatibility.  Every issue carries a fix
hint (which section to delete / change) so the operator can repair the
file, or create a new one.

Framework:
    validate_project_yaml(doc) -> list[YamlIssue]
    YamlIssue = (severity, message, location)

Rules are registered in ``_RULES`` and run in order; new rules are
added incrementally (phase 1 covers the retired flash operations).
severity="error" BLOCKS the load; severity="warning" is reported but
the load proceeds.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

SEVERITY_ERROR = "error"
SEVERITY_WARNING = "warning"

#: step names retired in M33 (Flash_GUI replaces them)
RETIRED_FLASH_STEPS = ("Flash FAT Firmware", "Flash OOBE Firmware")

#: sequence sections scanned for retired steps: (label, yaml key)
_SEQUENCE_SECTIONS = (
    ("ict", "ict_test_cases"),
    ("fct", "fct_test_cases"),
)


@dataclass
class YamlIssue:
    """One load-time validation finding."""

    severity: str
    message: str
    location: str

    def as_line(self) -> str:
        """One readable line (severity + location + fix hint)."""
        return f"{self.severity.upper()} {self.location}: {self.message}"


#: registered rules: callable(doc) -> list[YamlIssue]
_RULES: list = []


def register_rule(fn):
    """Register a validation rule (decorator)."""
    _RULES.append(fn)
    return fn


def rule_retired_flash_steps(doc: dict) -> list[YamlIssue]:
    """Phase-1 rule: the M33-retired flash operations may not appear in
    an ICT / FCT sequence - the rows must be deleted or replaced."""
    issues: list[YamlIssue] = []
    workflow = (doc or {}).get("test_workflow") or {}
    for label, key in _SEQUENCE_SECTIONS:
        for index, row in enumerate(workflow.get(key) or []):
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or "").strip()
            if name not in RETIRED_FLASH_STEPS:
                continue
            issues.append(YamlIssue(
                SEVERITY_ERROR,
                f"step row {name!r} uses the retired flash operation - "
                f"delete the row {name!r} under {label}: {key} or replace "
                f"it with a Flash_GUI step",
                f"{key}[{index}].name"))
    return issues


_RULES.append(rule_retired_flash_steps)


#: m118: a console row that can only PASS on "any output" is not a test.
FCT_ROW_NO_JUDGE_MSG = (
    "row has no judge: add expect_pass_re / expect_fail_re / "
    "capture_end_line, or set setup_only: true")
#: m118: the declared positive judge would be silently ignored.
FCT_CAPTURE_CONTRADICTION_MSG = (
    "capture_is_expected=false ignores expect_pass_re - remove one of "
    "the two")


def _fct_row_value(row: dict, params: dict, key: str):
    """One judge key of an FCT row: the published step params first,
    then the row itself (m118)."""
    value = params.get(key)
    if value not in (None, ""):
        return value
    return row.get(key)


def _fct_row_marker(row: dict) -> dict:
    marker = (row.get("op_params") or {}).get("fct_step") or {}
    return marker if isinstance(marker, dict) else {}


def rule_fct_row_without_judge(doc: dict) -> list[YamlIssue]:
    """m118: every published console step must carry a positive judge.

    The console executor used to PASS on any output (and on silence at
    timeout) when a row carried no expect_pass_re / expect_fail_re /
    capture_end_line.  Such a row is a configuration ERROR unless it
    declares itself a setup row (``setup_only: true``).  Operation /
    human-dialog / CLI / RF rows judge in their own executors.
    """
    issues: list[YamlIssue] = []
    workflow = (doc or {}).get("test_workflow") or {}
    judge_keys = ("expect_pass_re", "expect_fail_re", "capture_end_line",
                  "parse_summary", "setup_only", "fat_item")
    for index, row in enumerate(workflow.get("fct_test_cases") or []):
        if not isinstance(row, dict):
            continue
        marker = _fct_row_marker(row)
        # M160: only Console.serial / Console.ssh are capture rows; op /
        # dialog / CLI / transfer / RF rows judge through their own
        # evidence (the legacy step_type is gone).
        category = str(marker.get("category") or "")
        sub_type = str(marker.get("type") or "")
        if category != "Console" or sub_type not in ("serial", "ssh"):
            continue
        if row.get("enable") is False or row.get("skip") is True:
            continue
        params = dict(marker.get("params") or {})
        if params.get("skip") is True:
            continue
        if any(_fct_row_value(row, params, key) for key in judge_keys):
            continue
        # The node-06 editor stores the operator's comma-separated
        # keywords on the step itself (expect_pass / expect_fail); they
        # are a real judge even when params carries no single pattern.
        if marker.get("expect_pass") or marker.get("expect_fail"):
            continue
        issues.append(YamlIssue(SEVERITY_ERROR, FCT_ROW_NO_JUDGE_MSG,
                                f"fct_test_cases[{index}].name"))
    return issues


_RULES.append(rule_fct_row_without_judge)


#: M83: a Console.serial / Console.ssh row without a channel can never
#: reach the DUT; the executor reports a configuration ERROR at RUN time.
FCT_ROW_NO_CHANNEL_MSG = (
    "row has no console channel: select a configured channel (ser1 / "
    "ssh1) before saving")


def rule_fct_console_channel(doc: dict) -> list[YamlIssue]:
    """M83: every Console.serial / Console.ssh row names its channel."""
    issues: list[YamlIssue] = []
    workflow = (doc or {}).get("test_workflow") or {}
    for index, row in enumerate(workflow.get("fct_test_cases") or []):
        if not isinstance(row, dict):
            continue
        if row.get("enable") is False or row.get("skip") is True:
            continue
        marker = _fct_row_marker(row)
        if str(marker.get("category") or "") != "Console" \
                or str(marker.get("type") or "") not in ("serial", "ssh"):
            continue
        params = dict(marker.get("params") or {})
        if params.get("skip") is True:
            continue
        channel = str(marker.get("channel") or row.get("channel") or "")
        if channel.strip():
            continue
        issues.append(YamlIssue(SEVERITY_ERROR, FCT_ROW_NO_CHANNEL_MSG,
                                f"fct_test_cases[{index}].name"))
    return issues


_RULES.append(rule_fct_console_channel)


def rule_capture_is_expected_contradiction(doc: dict) -> list[YamlIssue]:
    """m118: ``capture_is_expected: false`` silently ignores a declared
    ``expect_pass_re`` - refuse the contradiction at load time."""
    issues: list[YamlIssue] = []
    workflow = (doc or {}).get("test_workflow") or {}
    for index, row in enumerate(workflow.get("fct_test_cases") or []):
        if not isinstance(row, dict):
            continue
        params = dict(_fct_row_marker(row).get("params") or {})
        if _fct_row_value(row, params, "capture_is_expected") is not False:
            continue
        if not str(_fct_row_value(row, params, "expect_pass_re")
                   or "").strip():
            continue
        issues.append(YamlIssue(
            SEVERITY_ERROR, FCT_CAPTURE_CONTRADICTION_MSG,
            f"fct_test_cases[{index}].name"))
    return issues


_RULES.append(rule_capture_is_expected_contradiction)


def _carries_retired_console_login(row: dict) -> bool:
    """M83: True when a project row still expands the retired login step.

    The published marker carries ``params.fct_console_login`` (the
    built step) or ``params.kind == "login"``; both name the removed
    row type.  Read-only: nothing here rewrites the row."""
    marker = ((row.get("op_params") or {}).get("fct_step") or {})
    params = dict(marker.get("params") or {})
    return (bool(params.get("fct_console_login"))
            or str(params.get("kind") or "") == "login")


def rule_retired_console_login_rows(doc: dict) -> list[YamlIssue]:
    """M83: ``Console: Login to the DUT`` is retired - a project YAML
    still carrying the row is an ERROR that names the replacement."""
    from .fct_test_config import retired_console_login_message
    issues: list[YamlIssue] = []
    workflow = (doc or {}).get("test_workflow") or {}
    for label, key in _SEQUENCE_SECTIONS:
        for index, row in enumerate(workflow.get(key) or []):
            if not isinstance(row, dict) or not _carries_retired_console_login(
                    row):
                continue
            name = str(row.get("name") or "").strip()
            issues.append(YamlIssue(
                SEVERITY_ERROR,
                retired_console_login_message(name),
                f"{key}[{index}].name"))
    return issues


_RULES.append(rule_retired_console_login_rows)


def rule_transfer_kind_without_params(doc: dict) -> list[YamlIssue]:
    """W3-3: a ``SerialPush`` / ``SerialPull`` row without its transfer
    marker would transfer nothing - refuse it at load time."""
    issues: list[YamlIssue] = []
    workflow = (doc or {}).get("test_workflow") or {}
    for label, key in _SEQUENCE_SECTIONS:
        for index, row in enumerate(workflow.get(key) or []):
            if not isinstance(row, dict):
                continue
            kind = str(row.get("kind") or "")
            if kind not in ("SerialPush", "SerialPull"):
                continue
            params = (((row.get("op_params") or {}).get("fct_step")
                       or {}).get("params") or {})
            if "fct_serial_transfer" in params:
                continue
            issues.append(YamlIssue(
                SEVERITY_ERROR,
                f"row kind '{kind}' carries no serial transfer parameters - "
                f"rebuild it from the Console panel's Serial Push / Pull editor",
                f"{key}[{index}].kind"))
    return issues


_RULES.append(rule_transfer_kind_without_params)


def _retired_network_op_name(row: dict) -> str:
    """M83: the retired op name a legacy row still expands, else ``""``.

    Reads the existing op payload only (``op_params.op`` /
    ``op_params.type`` and the published ``fct_step.params``); a row
    named like an op but not carrying it (kind != "op") is left alone."""
    from .steps import RETIRED_NETWORK_OPS
    op = dict(row.get("op_params") or {})
    marker = dict(op.get("fct_step") or {})
    params = dict(marker.get("params") or {})
    for candidate in (op.get("op"), params.get("op")):
        text = str(candidate or "")
        if text in RETIRED_NETWORK_OPS:
            return text
    if str(row.get("kind") or "") == "op":
        name = str(row.get("name") or "")
        if name in RETIRED_NETWORK_OPS:
            return name
    op_type = str(op.get("type") or params.get("type") or "")
    if op_type == "wifi_connect":
        return RETIRED_NETWORK_OPS[0]
    if op_type == "lan_setup":
        return RETIRED_NETWORK_OPS[1]
    return ""


def rule_retired_network_ops(doc: dict) -> list[YamlIssue]:
    """M83: the two M41 network-setup operations are retired - a project
    YAML still carrying one is an ERROR that names the replacement."""
    from .steps import retired_network_op_message
    issues: list[YamlIssue] = []
    workflow = (doc or {}).get("test_workflow") or {}
    for label, key in _SEQUENCE_SECTIONS:
        for index, row in enumerate(workflow.get(key) or []):
            if not isinstance(row, dict):
                continue
            name = _retired_network_op_name(row)
            if not name:
                continue
            issues.append(YamlIssue(
                SEVERITY_ERROR,
                retired_network_op_message(name),
                f"{key}[{index}].name"))
    return issues


_RULES.append(rule_retired_network_ops)


def _retired_fixture_op_name(row: dict) -> str:
    """v2-9a: the retired fixture op name a legacy row still carries,
    else ``""``.  Reads the existing op payload only (``op_params.op`` /
    the published ``fct_step.params``); the row name is checked for an
    ``op`` row so a test that merely mentions the words is left alone."""
    from .steps import RETIRED_FIXTURE_OPS
    op = dict(row.get("op_params") or {})
    marker = dict(op.get("fct_step") or {})
    params = dict(marker.get("params") or {})
    for candidate in (op.get("op"), params.get("op")):
        text = str(candidate or "")
        if text in RETIRED_FIXTURE_OPS:
            return text
    if str(row.get("kind") or "") == "op":
        name = str(row.get("name") or "")
        if name in RETIRED_FIXTURE_OPS:
            return name
    return ""


def rule_retired_fixture_ops(doc: dict) -> list[YamlIssue]:
    """v2-9a: the five per-signal fixture operations are retired - a
    project YAML still carrying one is an ERROR that names the single
    replacement.  No migration, no silent rename."""
    from .steps import retired_fixture_op_message
    issues: list[YamlIssue] = []
    workflow = (doc or {}).get("test_workflow") or {}
    for label, key in _SEQUENCE_SECTIONS:
        for index, row in enumerate(workflow.get(key) or []):
            if not isinstance(row, dict):
                continue
            name = _retired_fixture_op_name(row)
            if not name:
                continue
            issues.append(YamlIssue(
                SEVERITY_ERROR,
                retired_fixture_op_message(name),
                f"{key}[{index}].name"))
    return issues


_RULES.append(rule_retired_fixture_ops)


#: v2-9b: the one-row DAQ AI capture was replaced by a Start/End pair.
DAQ_AI_RETIRED_MESSAGE = (
    "the 'DAQ AI' capture row was retired — use 'DAQ AI Start' and "
    "'DAQ AI End' around the power step")


def rule_retired_daq_ai_row(doc: dict) -> list[YamlIssue]:
    """v2-9b: the single DAQ AI capture row is retired - a project YAML
    still carrying it is an ERROR that names the pair to use instead."""
    from .runner import DAQ_AI_STEP_NAME
    issues: list[YamlIssue] = []
    workflow = (doc or {}).get("test_workflow") or {}
    for label, key in _SEQUENCE_SECTIONS:
        for index, row in enumerate(workflow.get(key) or []):
            if not isinstance(row, dict):
                continue
            kind = str(row.get("kind") or "")
            name = str(row.get("name") or "")
            if kind != "DAQ AI" and name != DAQ_AI_STEP_NAME:
                continue
            issues.append(YamlIssue(
                SEVERITY_ERROR, DAQ_AI_RETIRED_MESSAGE,
                f"{key}[{index}].kind"))
    return issues


_RULES.append(rule_retired_daq_ai_row)


#: M83/C2b: the network profile a connect_wifi.sh row joins, mapped to
#: the Equipment card name + the SSID field it must match.
CONNECT_WIFI_PROFILES = {
    "router": ("Wi-Fi router", "router_ap_ssid"),
    "hotspot": ("Host PC hotspot (no router)", "hotspot_ssid"),
}

#: M83/C2b: a connect_wifi.sh row without a profile argument.
CONNECT_WIFI_NO_PROFILE_MESSAGE = (
    "connect_wifi.sh row has no network profile argument — add 'router' or "
    "'hotspot' after the script path, otherwise the run fails at Connect "
    "DUT to AP")


def _row_send_text(row: dict) -> str:
    """The command text of one row, read from the authored model or the
    published ``fct_step`` marker (whatever the row carries)."""
    if not isinstance(row, dict):
        return ""
    marker = dict((row.get("op_params") or {}).get("fct_step") or {})
    params = dict(marker.get("params") or {})
    texts = (row.get("send"), marker.get("command"), params.get("send"))
    return "\n".join(text for text in texts
                     if isinstance(text, str) and text)


def _connect_wifi_profile(text: str) -> str:
    """``router`` / ``hotspot`` when the row passes one after the path."""
    match = re.search(r"connect_wifi\.sh\s+(router|hotspot)\b", text)
    return match.group(1) if match else ""


def _connect_wifi_rows(doc: dict):
    """(section key, index, row, send text) for every connect_wifi.sh row."""
    workflow = (doc or {}).get("test_workflow") or {}
    for _label, key in _SEQUENCE_SECTIONS:
        for index, row in enumerate(workflow.get(key) or []):
            text = _row_send_text(row)
            if "connect_wifi.sh" in text:
                yield key, index, row, text


def _connect_wifi_script_text(doc: dict) -> str:
    """The project's ``connect_wifi.sh`` text, or ``""`` when the project
    carries no assets copy (the built-in template is never compared)."""
    part = str(((doc or {}).get("product") or {}).get("part_number")
               or "").strip()
    if not part:
        return ""
    from .assets_config import custom_assets_dir
    folder = custom_assets_dir(part)
    path = os.path.join(folder, "resources", "scripts", "connect_wifi.sh")
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def _equipment_ssid(doc: dict, field: str) -> str:
    router = (((doc or {}).get("equipment") or {}).get("peripherals")
              or {}).get("router") or {}
    return str(router.get(field) or "").strip()


def rule_connect_wifi_needs_profile(doc: dict) -> list[YamlIssue]:
    """M83/C2b: a connect_wifi.sh row must name the profile it joins."""
    issues: list[YamlIssue] = []
    for key, index, _row, text in _connect_wifi_rows(doc):
        if _connect_wifi_profile(text):
            continue
        issues.append(YamlIssue(
            SEVERITY_WARNING, CONNECT_WIFI_NO_PROFILE_MESSAGE,
            f"{key}[{index}].name"))
    return issues


_RULES.append(rule_connect_wifi_needs_profile)


def rule_connect_wifi_ssid_matches_equipment(doc: dict,
                                             script_text=None) -> list[YamlIssue]:
    """M83/C2b: the profile's SSID in the script must match Equipment.

    Only the SSID is compared; a password never leaves the script and an
    empty Equipment SSID is C11's own warning (not double-reported)."""
    from .assets_config import parse_ap_profile_values
    script = (_connect_wifi_script_text(doc) if script_text is None
              else str(script_text))
    if not script:
        return []
    values = parse_ap_profile_values(script)
    issues: list[YamlIssue] = []
    for key, index, _row, text in _connect_wifi_rows(doc):
        profile = _connect_wifi_profile(text)
        if not profile:
            continue
        card, field = CONNECT_WIFI_PROFILES[profile]
        script_ssid = values.get(f"AP_PROFILE_{profile.upper()}_SSID", "")
        equipment_ssid = _equipment_ssid(doc, field)
        if not script_ssid or not equipment_ssid:
            continue
        if script_ssid == equipment_ssid:
            continue
        issues.append(YamlIssue(
            SEVERITY_WARNING,
            f"connect_wifi.sh profile '{profile}' joins SSID "
            f"'{script_ssid}' but the Equipment page '{card}' AP SSID is "
            f"'{equipment_ssid}' — the DUT joins the script's AP; update "
            "one of the two",
            f"{key}[{index}].name"))
    return issues


_RULES.append(rule_connect_wifi_ssid_matches_equipment)


#: M83/C7: the exact ERROR text naming the missing SSH channel.
SFTP_NEEDS_SSH_MESSAGE = ("SSH SFTP steps need at least one SSH channel — "
                          "add it in the Console panel (Test Work Flow page)")


def _row_is_sftp_transfer(row: dict) -> bool:
    """M83/C7: True when the row is an SSH SFTP push/pull.

    Reads existing row data only (the authored ``kind`` label or the
    published ``fct_step.params`` kind / action)."""
    if not isinstance(row, dict):
        return False
    kind = str(row.get("kind") or "")
    if "SFTP" in kind.upper():
        return True
    marker = dict((row.get("op_params") or {}).get("fct_step") or {})
    params = dict(marker.get("params") or {})
    return (str(params.get("kind") or "") in ("sftp_put", "sftp_get")
            or str(params.get("action") or "") in ("sftp_put", "sftp_get"))


def _ssh_channel_entries(doc: dict) -> list:
    """The project's configured SSH console channels (``console`` section)."""
    entries = (doc or {}).get("console") or []
    return [entry for entry in entries
            if isinstance(entry, dict)
            and str(entry.get("kind") or "") == "ssh"]


def rule_sftp_needs_ssh_channel(doc: dict,
                                connected_keys=None) -> list[YamlIssue]:
    """M83/C7: an SFTP row needs a configured SSH channel, and the run
    needs that channel connected.

    * SFTP row present, no SSH channel in the ``console`` section ->
      ERROR (the sequence cannot execute the transfer);
    * SFTP row present, SSH channel configured but none of the
      configured keys is connected -> warning (a load-time / save-time
      advisory; the runtime pre-run check refuses the run).

    ``connected_keys`` is the set of channel keys currently connected.
    ``None`` means "connection state unknown" -> the warning is not
    emitted (load time never guesses).
    """
    workflow = (doc or {}).get("test_workflow") or {}
    rows = [row for row in (workflow.get("fct_test_cases") or [])
            if isinstance(row, dict)]
    sftp_rows = [row for row in rows if _row_is_sftp_transfer(row)]
    if not sftp_rows:
        return []
    entries = _ssh_channel_entries(doc)
    if not entries:
        return [YamlIssue(SEVERITY_ERROR, SFTP_NEEDS_SSH_MESSAGE,
                          "console")]
    if connected_keys is None:
        return []
    # the console section is applied in row order: ssh entries become
    # ssh1, ssh2 ... (multi_console.apply_yaml_channels)
    ssh_keys = [f"ssh{i + 1}" for i in range(len(entries))]
    if any(key in connected_keys for key in ssh_keys):
        return []
    return [YamlIssue(
        SEVERITY_WARNING,
        "the SSH channel is configured but not connected — connect it in "
        "the Console panel (Test Work Flow page) before the run",
        "console")]


_RULES.append(rule_sftp_needs_ssh_channel)


#: M83/C8: the removed opt-in key.
LEGACY_SEND_CONSOLE_ANSWER_MSG = (
    "send_console_answer was removed — the answer is sent only by the "
    "*toConsole kinds")
#: M83/C8: answer payloads stored on a plain Message kind are ignored.
LEGACY_PLAIN_PAYLOAD_MSG = (
    "send_yes / send_no are ignored — a plain Message kind never writes "
    "to the console")


def _is_plain_message_row(row: dict) -> bool:
    """True when the row is one of the three plain Message kinds."""
    from .fct_test_config import PLAIN_MESSAGE_KINDS
    label = str(row.get("type") or row.get("kind") or "")
    if label in PLAIN_MESSAGE_KINDS:
        return True
    if label.lower() == "message":
        # a ConsoleCommand-shaped row: the kind is carried by the wait
        # flag (a *toConsole row always waits)
        return not bool(row.get("wait_enabled", False))
    return False


def _legacy_message_rows(doc: dict):
    """Every stored Message-row mapping the document carries (yielded as
    ``(location, name, mapping)``).  Reads existing keys only."""
    import yaml as _yaml
    from .step_types import STEP_TYPE_TO_KIND
    workflow = (doc or {}).get("test_workflow") or {}
    for index, row in enumerate(workflow.get("fct_test_cases") or []):
        if not isinstance(row, dict):
            continue
        marker = dict((row.get("op_params") or {}).get("fct_step") or {})
        params = dict(marker.get("params") or {})
        # M160: the six-kind label derives from the step marker
        # (category + type) - the top-level case kind is never read.
        category = str(marker.get("category") or "")
        sub_type = str(marker.get("type") or "")
        params.setdefault(
            "kind", STEP_TYPE_TO_KIND.get((category, sub_type), ""))
        if category == "Message":
            yield (f"fct_test_cases[{index}]",
                   str(marker.get("name") or row.get("name") or ""), params)
    state = (doc or {}).get("yaml_build_state") or {}
    params = (((state.get("modules") or {}).get("fct_build") or {})
              .get("params")) or {}
    text = str(params.get("fct_steps_yaml") or "")
    if text.strip():
        try:
            node = _yaml.safe_load(text) or {}
        except _yaml.YAMLError:
            node = {}
        fct = (node.get("fct") if isinstance(node, dict) else None) or {}
        for index, step in enumerate(fct.get("steps") or []):
            if not isinstance(step, dict):
                continue
            if str(step.get("type") or "") in (
                    "MessageOK", "MessageYesNo", "MessageGoStop",
                    "MessageOKtoConsole", "MessageYesNotoConsole",
                    "MessageGoStoptoConsole"):
                yield (f"fct_steps_yaml.steps[{index}]",
                       str(step.get("name") or ""), step)
    text = str(params.get("fct_test_config_yaml") or "")
    if text.strip():
        try:
            node = _yaml.safe_load(text) or {}
        except _yaml.YAMLError:
            node = {}
        cfg = (node.get("fct_test_config")
               if isinstance(node, dict) else None) or {}
        for index, cmd in enumerate(
                (cfg.get("console") or {}).get("test_commands") or []):
            if isinstance(cmd, dict) and str(cmd.get("kind") or "") == "message":
                yield (f"test_commands[{index}]",
                       str(cmd.get("name") or ""), cmd)


def rule_legacy_message_console_keys(doc: dict) -> list[YamlIssue]:
    """M83/C8: report the removed console-answer keys.

    * ``send_console_answer`` present -> warning; the value is ignored.
    * a PLAIN Message row still carrying ``send_yes`` / ``send_no`` ->
      one warning per row; the values are ignored, never stripped.
    """
    issues: list[YamlIssue] = []
    seen: set = set()
    for location, name, row in _legacy_message_rows(doc):
        if "send_console_answer" in row:
            key = ("removed", name)
            if key not in seen:
                seen.add(key)
                issues.append(YamlIssue(SEVERITY_WARNING,
                                        LEGACY_SEND_CONSOLE_ANSWER_MSG,
                                        location))
        if (_is_plain_message_row(row)
                and ("send_yes" in row or "send_no" in row)):
            key = ("payload", name)
            if key not in seen:
                seen.add(key)
                issues.append(YamlIssue(
                    SEVERITY_WARNING,
                    f"row {name!r}: {LEGACY_PLAIN_PAYLOAD_MSG}", location))
    return issues


_RULES.append(rule_legacy_message_console_keys)


#: M83/C9: legacy power setpoints vs the Equipment truth.
LEGACY_POWER_SETPOINT_MSG = ("voltage/current in the step are superseded by "
                             "equipment.psu.params")
#: M83/C9: the two dead scheduling fields.
LEGACY_OP_WAIT_MSG = ("op_wait_ms/op_timeout_ms are not consumed — removed "
                      "from the editor")


def _power_row_has_setpoints(op: dict) -> bool:
    return (isinstance(op, dict)
            and str(op.get("type") or "") == "power"
            and ("voltage" in op or "current" in op))


def rule_legacy_operation_fields(doc: dict) -> list[YamlIssue]:
    """M83/C9: report the dead / superseded operation-row fields."""
    import yaml as _yaml
    issues: list[YamlIssue] = []
    seen: set = set()
    workflow = (doc or {}).get("test_workflow") or {}
    for index, row in enumerate(workflow.get("fct_test_cases") or []):
        if not isinstance(row, dict):
            continue
        op = dict(row.get("op_params") or {})
        if _power_row_has_setpoints(op):
            name = str(row.get("name") or "")
            key = ("power", name)
            if key not in seen:
                seen.add(key)
                issues.append(YamlIssue(
                    SEVERITY_WARNING,
                    f"row {index + 1} ({name}): "
                    f"{LEGACY_POWER_SETPOINT_MSG}",
                    f"fct_test_cases[{index}].op_params"))
    state = (doc or {}).get("yaml_build_state") or {}
    params = (((state.get("modules") or {}).get("fct_build") or {})
              .get("params")) or {}
    text = str(params.get("fct_steps_yaml") or "")
    if text.strip():
        try:
            node = _yaml.safe_load(text) or {}
        except _yaml.YAMLError:
            node = {}
        fct = (node.get("fct") if isinstance(node, dict) else None) or {}
        for index, step in enumerate(fct.get("steps") or []):
            if not isinstance(step, dict):
                continue
            name = str(step.get("name") or "")
            if "op_wait_ms" in step or "op_timeout_ms" in step:
                key = ("wait", name)
                if key not in seen:
                    seen.add(key)
                    issues.append(YamlIssue(
                        SEVERITY_WARNING,
                        f"op row {name!r}: {LEGACY_OP_WAIT_MSG}",
                        f"fct_steps_yaml.steps[{index}]"))
            if _power_row_has_setpoints(step.get("op_params") or {}):
                key = ("power", name)
                if key not in seen:
                    seen.add(key)
                    issues.append(YamlIssue(
                        SEVERITY_WARNING,
                        f"row {index + 1} ({name}): "
                        f"{LEGACY_POWER_SETPOINT_MSG}",
                        f"fct_steps_yaml.steps[{index}].op_params"))
    return issues


_RULES.append(rule_legacy_operation_fields)


#: M83/C10: instrument identity is the Equipment key.
INSTRUMENT_KEYS_HINT = "daq973a / u2355a / psu"


def _op_instrument_rows(doc: dict):
    """Yield ``(location, name, op_params)`` for every operation row."""
    import yaml as _yaml
    workflow = (doc or {}).get("test_workflow") or {}
    for index, row in enumerate(workflow.get("fct_test_cases") or []):
        if not isinstance(row, dict):
            continue
        op = dict(row.get("op_params") or {})
        if str(op.get("type") or "") in ("instruments", "reset"):
            yield (f"fct_test_cases[{index}]", str(row.get("name") or ""), op)
    state = (doc or {}).get("yaml_build_state") or {}
    params = (((state.get("modules") or {}).get("fct_build") or {})
              .get("params")) or {}
    text = str(params.get("fct_steps_yaml") or "")
    if text.strip():
        try:
            node = _yaml.safe_load(text) or {}
        except _yaml.YAMLError:
            node = {}
        fct = (node.get("fct") if isinstance(node, dict) else None) or {}
        for index, step in enumerate(fct.get("steps") or []):
            if not isinstance(step, dict):
                continue
            op = dict(step.get("op_params") or {})
            if str(op.get("type") or "") in ("instruments", "reset"):
                yield (f"fct_steps_yaml.steps[{index}]",
                       str(step.get("name") or ""), op)


def rule_instrument_keys(doc: dict) -> list[YamlIssue]:
    """M83/C10: only the Equipment keys are valid instrument values.

    A legacy abbreviation is reported as a warning (the model is
    normalised in memory); an unmapped value is a build ERROR."""
    from .instruments import INSTRUMENT_ALIASES, normalize_instrument_key
    issues: list[YamlIssue] = []
    seen: set = set()
    for location, name, op in _op_instrument_rows(doc):
        values = op.get("instruments") or []
        unknown = [value for value in values
                   if normalize_instrument_key(value) is None]
        legacy = [value for value in values
                  if str(value) in INSTRUMENT_ALIASES]
        key = ("unknown", name)
        if unknown and key not in seen:
            seen.add(key)
            issues.append(YamlIssue(
                SEVERITY_ERROR,
                f"op row {name!r}: unknown instrument "
                f"{unknown[0]!r} — use the equipment keys "
                f"({INSTRUMENT_KEYS_HINT})", location))
        key = ("legacy", name)
        if legacy and key not in seen:
            seen.add(key)
            issues.append(YamlIssue(
                SEVERITY_WARNING,
                f"op row {name!r}: legacy instrument abbreviations "
                f"{legacy} are normalised to the equipment keys",
                location))
    return issues


_RULES.append(rule_instrument_keys)


def rule_bt_pair_zero_count(doc: dict) -> list[YamlIssue]:
    """M83/C11: a BT Pair row with l2ping <= 0 disables the data-path
    check - report it (warning only, the row still runs the pair)."""
    import yaml as _yaml
    issues: list[YamlIssue] = []
    seen: set = set()

    def _check(location: str, name: str, params: dict, subtest: str) -> None:
        count = int(params.get("l2ping", 0) or 0)
        if subtest == "pair" and count <= 0 and name not in seen:
            seen.add(name)
            issues.append(YamlIssue(
                SEVERITY_WARNING,
                f"row {name!r}: L2CAP ping count is {count} — l2ping "
                "disabled (the pair itself still runs)", location))

    workflow = (doc or {}).get("test_workflow") or {}
    for index, row in enumerate(workflow.get("fct_test_cases") or []):
        if not isinstance(row, dict):
            continue
        marker = dict((row.get("op_params") or {}).get("fct_step") or {})
        params = dict(marker.get("params") or {})
        subtest = str((marker.get("params") or {}).get("rf_subtest")
                      or row.get("rf_subtest") or "")
        if subtest == "pair" or "pair" in str(row.get("kind") or "").lower():
            _check(f"fct_test_cases[{index}]",
                   str(row.get("name") or marker.get("name") or ""),
                   params, "pair")
    state = (doc or {}).get("yaml_build_state") or {}
    module = (((state.get("modules") or {}).get("fct_build") or {})
              .get("params")) or {}
    text = str(module.get("fct_steps_yaml") or "")
    if text.strip():
        try:
            node = _yaml.safe_load(text) or {}
        except _yaml.YAMLError:
            node = {}
        fct = (node.get("fct") if isinstance(node, dict) else None) or {}
        for index, step in enumerate(fct.get("steps") or []):
            if not isinstance(step, dict):
                continue
            if "pair" not in str(step.get("type") or "").lower():
                continue
            _check(f"fct_steps_yaml.steps[{index}]",
                   str(step.get("name") or ""), dict(step), "pair")
    return issues


_RULES.append(rule_bt_pair_zero_count)


#: M83/C12: the row-level flash keys are retired.
LEGACY_FLASH_PATH_MSG = ("flash_gui_path is ignored — set the Flash Tool "
                         "Path on the Equipment page (HOST PC)")
LEGACY_FLASH_MESSAGE_MSG = ("flash_gui_message was merged into "
                            "flash_gui_prompt — the prompt keeps its value")


def rule_legacy_flash_gui_keys(doc: dict) -> list[YamlIssue]:
    """M83/C12: report the retired flash-row keys (warnings only)."""
    import yaml as _yaml
    issues: list[YamlIssue] = []
    seen: set = set()

    def _check(location: str, name: str, row: dict) -> None:
        if "flash_gui_path" in row and ("path", name) not in seen:
            seen.add(("path", name))
            issues.append(YamlIssue(SEVERITY_WARNING,
                                    LEGACY_FLASH_PATH_MSG, location))
        if "flash_gui_message" in row and ("msg", name) not in seen:
            seen.add(("msg", name))
            issues.append(YamlIssue(SEVERITY_WARNING,
                                    LEGACY_FLASH_MESSAGE_MSG, location))

    workflow = (doc or {}).get("test_workflow") or {}
    for index, row in enumerate(workflow.get("fct_test_cases") or []):
        if not isinstance(row, dict):
            continue
        marker = dict((row.get("op_params") or {}).get("fct_step") or {})
        params = dict(marker.get("params") or {})
        _check(f"fct_test_cases[{index}]",
               str(row.get("name") or marker.get("name") or ""), params)
    state = (doc or {}).get("yaml_build_state") or {}
    module = (((state.get("modules") or {}).get("fct_build") or {})
              .get("params")) or {}
    text = str(module.get("fct_steps_yaml") or "")
    if text.strip():
        try:
            node = _yaml.safe_load(text) or {}
        except _yaml.YAMLError:
            node = {}
        fct = (node.get("fct") if isinstance(node, dict) else None) or {}
        for index, step in enumerate(fct.get("steps") or []):
            if not isinstance(step, dict):
                continue
            if str(step.get("type") or "") != "Flash_GUI":
                continue
            _check(f"fct_steps_yaml.steps[{index}]",
                   str(step.get("name") or ""), step)
    return issues


_RULES.append(rule_legacy_flash_gui_keys)


#: M79: row kinds that only report that the step ran / were skipped.
#: They can never judge the DUT itself, so they do not make a sequence
#: a "real test" sequence.  Everything else (console capture / wait,
#: WIFI, Bluetooth, SFTP, SendtoCLI with expectations, human-confirm
#: gates, external-tool message checks, ICT measurements) counts.
_NON_TEST_KINDS = frozenset({
    "op", "delay", "messageok", "messageoktoconsole",
})

#: stage name fragment -> (canonical label, sequence key)
_STAGE_SECTIONS = (
    ("ict", "ICT", "ict_test_cases"),
    ("fct", "FCT", "fct_test_cases"),
)


def _row_is_real_test(row: dict) -> bool:
    """True when the row can produce a PASS/FAIL about the DUT.

    Not a real test: a skipped / disabled row (runs as Ignore), an
    ``op`` row (reports Done), a Delay, and a notice-only MessageOK
    row.  The check reads EXISTING row data only - no new YAML field."""
    if not isinstance(row, dict):
        return False
    if row.get("skip") is True or row.get("enable") is False:
        return False
    marker = ((row.get("op_params") or {}).get("fct_step") or {})
    params = dict(marker.get("params") or {})
    if params.get("skip") is True or params.get("op"):
        return False
    if params.get("fct_delay_ms") is not None:
        return False
    from .step_types import STEP_TYPE_TO_KIND
    kind = str(STEP_TYPE_TO_KIND.get(
        (str(marker.get("category") or ""),
         str(marker.get("type") or "")), "")).strip().lower()
    return kind not in _NON_TEST_KINDS


def rule_sequence_has_real_test(doc: dict) -> list[YamlIssue]:
    """M79: every ENABLED, explicitly configured stage must contain at
    least one real test (a row that can judge the DUT, not only report
    Done / Ignore).  A disabled stage (and a stage with no sequence
    section at all) is exempt."""
    from .sequence import _stage_flow
    issues: list[YamlIssue] = []
    workflow = (doc or {}).get("test_workflow") or {}
    checked: set = set()
    for entry in _stage_flow(doc or {}):
        if not entry.get("enable", True):
            continue
        low = str(entry.get("stage") or "").lower()
        label, key = "", ""
        for fragment, canonical, section in _STAGE_SECTIONS:
            if fragment in low:
                label, key = canonical, section
                break
        if not key or key in checked:
            continue
        if key not in workflow:
            # no sequence configured for this stage -> nothing to judge
            continue
        checked.add(key)
        rows = [row for row in (workflow.get(key) or [])
                if isinstance(row, dict)]
        if not rows:
            issues.append(YamlIssue(
                SEVERITY_ERROR,
                f"{label} sequence is empty - no test is defined",
                key))
            continue
        if not any(_row_is_real_test(row) for row in rows):
            issues.append(YamlIssue(
                SEVERITY_ERROR,
                f"{label} sequence contains no valid test (every row is "
                f"Done / Ignore / Delay / notice) - add at least one real "
                f"test",
                key))
    return issues


_RULES.append(rule_sequence_has_real_test)


def validate_project_yaml(doc: dict, connected_keys=None,
                          script_text=None) -> list[YamlIssue]:
    """Run every registered rule on a parsed project YAML document.

    ``connected_keys`` (M83/C7): the console channel keys that are
    currently connected, passed to the rules that can use it. ``None``
    means the caller has no runtime state - the rules then report only
    what the document itself proves.

    ``script_text`` (M83/C2b): the project's ``connect_wifi.sh`` text,
    passed to the rules that compare the script against Equipment. ``None``
    lets the rule read the project assets copy itself."""
    issues: list[YamlIssue] = []
    for rule in _RULES:
        names = rule.__code__.co_varnames[:rule.__code__.co_argcount]
        kwargs = {}
        if "connected_keys" in names:
            kwargs["connected_keys"] = connected_keys
        if "script_text" in names:
            kwargs["script_text"] = script_text
        issues.extend(rule(doc, **kwargs) or [])
    return issues


def blocking_issues(issues: list[YamlIssue]) -> list[YamlIssue]:
    """Only the issues that must stop the load (severity == error)."""
    return [issue for issue in issues
            if issue.severity == SEVERITY_ERROR]


def format_issues(issues: list[YamlIssue]) -> str:
    """Dialog text: one line per issue + the repair suggestion."""
    lines = [issue.as_line() for issue in issues]
    lines.append("")
    lines.append("Edit the YAML file to delete / change the listed rows, "
                 "or create a new YAML project.")
    return "\n".join(lines)
