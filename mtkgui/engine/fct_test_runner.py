# -*- coding: utf-8 -*-
"""fct_test_runner — P3-B5 FCT test executor.

* ``console_send_and_expect`` — the spec §4.2 output-stream matching
  algorithm: reset the input buffer, send, keep reading within the
  timeout, ``expect_fail`` wins over ``expect_pass`` (regex), timeout
  returns ``TIMEOUT`` (FAIL) — never blocks forever;
* ``FctTestRunner`` — orchestrates one FCT cycle for a Linux DUT:
  console login + test commands (serial), the DUT driver-load command
  (serial), then the host-side RF tests through the B4 adapters
  (``WifiAdapter`` / ``BluetoothAdapter``); produces per-step results
  and the plain-text report (spec §5.3).

Engine layer: no Qt.  The serial side is any pyserial-like object
(``write(bytes)`` / ``read(n)`` / ``reset_input_buffer()``) — the
real bench uses ``serial.Serial``, tests use fakes.
"""
from __future__ import annotations

import os
import platform
import re
import subprocess
import time
from datetime import datetime

from .fct_test_config import FctTestConfig, flash_gui_message
from .fct_vars import build_static_variables, render_variables
from .host_platform import host_bt_identity

# ---------------------------------------------------------------------------
# m119: console text hygiene
#
# A DUT console separates lines with a bare CR (`\r`) and the tty echo of
# the command we just sent sits in the same stream.  Both break judgement:
#
# * regex `.` matches `\r`, so a `.*` pattern spanned lines and a stale
#   banner line ("Minimum throughput per direction: 100.0 Mbits/sec")
#   satisfied the iperf pattern -> a fabricated PASS at exactly the limit;
# * the echo carries the command text, so a marker string that appears
#   inside the command satisfied its own judge 3 s after send.
#
# Therefore: normalise every line break to `\n` before matching, and drop
# the echo fragments of the sent command before judging.
# ---------------------------------------------------------------------------
_LINE_BREAK = re.compile(r"\r\n|\r")
_PROMPT_SPLIT = ("# ", "$ ")
_ECHO_MIN_FRAGMENT = 12


def normalize_console_text(text: str) -> str:
    """Return `text` with every CR/CRLF turned into a plain LF."""
    return _LINE_BREAK.sub("\n", text or "")


def _echo_body(line: str) -> str:
    """Strip a shell prompt prefix ("root@dut:~/dir# ") off an echo line."""
    body = line.strip()
    for sep in _PROMPT_SPLIT:
        if sep in body:
            body = body.rsplit(sep, 1)[1].strip()
    return body


def strip_sent_echo(text: str, sent_lines) -> str:
    """Drop lines that are (a fragment of) the command we just sent.

    A wrapped tty echo splits the command into physical lines, so an echo
    fragment is accepted when it is a contiguous 12+ character substring
    of the sent command (or the whole command).  Only such fragments are
    removed - real output is never a substring of our own command.
    """
    sent = [str(s) for s in (sent_lines or []) if str(s).strip()]
    if not sent:
        return text
    # the tty echo reproduces the command FROM ITS START, possibly
    # wrapped over several physical lines.  Track the not-yet-echoed
    # remainder of each command: a line only counts as echo while it
    # continues at that offset, so a reported marker that merely shares
    # its literal text with the command ("BT_DISCOVERABLE_OK") is never
    # eaten.
    rem = {cmd: cmd for cmd in sent}
    keep = []
    echo_done = False
    for line in normalize_console_text(text).split("\n"):
        if not echo_done:
            body = _echo_body(line).strip()
            matched = None
            if body:
                for cmd in sent:
                    rest = rem[cmd].lstrip()
                    if rest.startswith(body):
                        matched = (cmd, len(body))
                        break
            if matched is not None:
                cmd, advance = matched
                rem[cmd] = rem[cmd].lstrip()[advance:]
                continue
            echo_done = True
        keep.append(line)
    return "\n".join(keep)


def _build_cmd_vars(w, b) -> dict:
    """{{token}} deployment map for console send / SFTP rendering.

    M200: the static variable table is shared with the production
    ``fct_exec`` path (``mtkgui.engine.fct_vars``); this wrapper keeps
    the historic None / empty-value fallbacks used by the legacy runner
    and its tests.
    """
    values = build_static_variables(wifi=w, bluetooth=b)
    # The legacy runner discovers the Host LAN address at run time when
    # the YAML leaves it empty; preserve that behaviour.
    values["host_ip"] = str(getattr(w, "host_ip", None)
                            or host_lan_ip() or "")
    # M117: an unknown address keeps the literal token, so the DUT-side
    # guard still reports BT_L2CAP_UNCONFIGURED instead of `l2ping ""`.
    addr = host_bt_identity()[1] or "{{host_bt_addr}}"
    values["host_bt_addr"] = addr
    return {
        "ssid": values.get("ssid", ""),
        "password": values.get("password", ""),
        "host_ip": values.get("host_ip", ""),
        "host_wired_ip": values.get("host_wired_ip", ""),
        "host_wifi_ip": values.get("host_wifi_ip", ""),
        "router_ip": values.get("router_ip", ""),
        "router_ap_ssid": values.get("router_ap_ssid", ""),
        "router_ap_password": values.get("router_ap_password", ""),
        "bt_name": values.get("bt_name", ""),
        "dut_bt_name": values.get("dut_bt_name", ""),
        "dut_bt_addr": values.get("dut_bt_addr", ""),
        "host_bt_name": values.get("host_bt_name", ""),
        "host_bt_addr": values.get("host_bt_addr", ""),
        "dut_wifi_ssid": values.get("dut_wifi_ssid", ""),
        "dut_wifi_interface": values.get("dut_wifi_interface", ""),
        "dut_ssh_ip": values.get("dut_ssh_ip", ""),
        "dut_ssh_user": values.get("dut_ssh_user", ""),
        "ser1_port": values.get("ser1_port", ""),
        "ser2_port": values.get("ser2_port", ""),
        "ser3_port": values.get("ser3_port", ""),
        "ser4_port": values.get("ser4_port", ""),
    }


def host_lan_ip() -> str:
    """Best-effort Host PC LAN IPv4 (iperf server address the DUT client
    connects to). macOS: ipconfig getifaddr en0..; Linux: hostname -I."""
    import platform
    import subprocess
    if platform.system() == "Darwin":
        tries = [["ipconfig", "getifaddr", ifc]
                 for ifc in ("en0", "en1", "en2")]
    else:
        tries = [["hostname", "-I"], ["ip", "-4", "addr"]]
    for cmd in tries:
        try:
            out = subprocess.run(cmd, capture_output=True, text=True,
                                 timeout=5).stdout.split()
        except Exception:                   # noqa: BLE001
            continue
        for tok in out:
            parts = tok.split(".")
            if len(parts) == 4 and all(p.isdigit() for p in parts):
                a, b = int(parts[0]), int(parts[1])
                if a not in (0, 127) and not (a == 169 and b == 254):
                    return tok
    return ""


def _flash_gui_process_running(path: str) -> bool:
    """True when the third-party flash GUI executable is already running.

    Windows: ``tasklist /FI "IMAGENAME eq <basename>"``; macOS / Linux:
    ``pgrep -f <basename>`` (M33).  Any failure of the detection tool is
    treated as "not running" so the caller falls back to launching the
    GUI - detection is best effort and never blocks the run.
    """
    name = os.path.basename(str(path or "").strip())
    if not name:
        return False
    try:
        if platform.system() == "Windows":
            out = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {name}"],
                capture_output=True, text=True, timeout=10).stdout
            return name.lower() in (out or "").lower()
        out = subprocess.run(["pgrep", "-f", name],
                             capture_output=True, text=True, timeout=10)
        return bool((out.stdout or "").strip())
    except Exception:                   # noqa: BLE001 - best effort
        return False


#: host-side (mac) command set — B4-verified on macOS 15 (spec:
#: deprecated airport / networksetup -getairportnetwork are NOT used)
WIFI_MAC_CMDS = {
    "list_networks_cmd":
        "networksetup -listpreferredwirelessnetworks en0",
    "list_networks_parse": "preferred",
    "remove_network_cmd":
        'networksetup -removepreferredwirelessnetwork en0 "{{ssid}}"',
    "connect_cmd":
        'networksetup -setairportnetwork en0 "{{ssid}}" "{{password}}"',
    "add_network_cmd":
        'networksetup -addpreferredwirelessnetwork en0 "{{ssid}}"',
    "rssi_cmd": "system_profiler SPAirPortDataType",
    "rssi_parse": r"Signal / Noise: (-?\d+) dBm",
    "gateway_cmd": "route -n get default",
    "gateway_parse": r"gateway:\s+(\S+)",
    "ping_cmd": "ping -c {{count}} {{gateway}}",
}
BT_MAC_CMDS = {
    "scan_cmd": "blueutil --inquiry {{seconds}}",
    "addr_parse": r"([0-9a-fA-F:-]{17})",
    "connect_cmd": "blueutil --connect {{addr}}",
    "verify_cmd": "blueutil --is-connected {{addr}}",
    "disconnect_cmd": "blueutil --disconnect {{addr}}",
    "rssi_cmd": "system_profiler SPBluetoothDataType",
    "rssi_parse": r"RSSI: (-?\d+)",
    # After blueutil --connect the A2DP sink takes ~1-3 s to enumerate in
    # CoreAudio; switching immediately fails (exit 1). Poll for the output
    # device to appear, then switch (up to ~20 s, inside the tone timeout).
    "audio_switch_cmd": (
        'for i in $(seq 1 20); do '
        'SwitchAudioSource -a 2>/dev/null | grep -qi "{{name}}" && '
        '{ SwitchAudioSource -s "{{name}}" && exit 0; }; '
        'sleep 1; done; exit 1'),
    "tone_cmd": "afplay -t {{duration}} {{tone}}",
}

#: host-side (Windows) Wi-Fi command set (m23) - built-in ``netsh wlan``
#: family, no external tools.  SAME keys as WIFI_MAC_CMDS.
#: NOTE: the RSSI source is a PERCENTAGE (0-100) of an ideal link, not
#: dBm (netsh exposes no dBm) - the documented approximation: finding
#: the SSID + the signal percentage is still a valid PASS criterion.
#: ``connect_cmd`` requires an existing WLAN profile (first successful
#: connect stores one); the explicit ``add_network_cmd`` needs a profile
#: XML and is intentionally unsupported (the competing-network restore
#: treats its failure as a warning, macOS auto-rejoin has no Windows
#: equivalent).
WIFI_MAC_CMDS_WINDOWS = {
    "list_networks_cmd": "netsh wlan show networks",
    "list_networks_parse": "netsh",
    "remove_network_cmd": 'netsh wlan delete profile name="{{ssid}}"',
    "connect_cmd": 'netsh wlan connect name="{{ssid}}"',
    "add_network_cmd":
        'cmd /c echo explicit profile add needs a profile XML on '
        'Windows (first connect stores it) & exit 1',
    "rssi_cmd": "netsh wlan show networks mode=bssid",
    "rssi_parse": r"Signal\s*:\s*(\d+)%",
    "gateway_cmd":
        'powershell -NoProfile -Command "Get-NetIPConfiguration | '
        'Where-Object {$_.IPv4DefaultGateway} | Select-Object -First 1 '
        '-ExpandProperty IPv4DefaultGateway -ExpandProperty NextHop"',
    "gateway_parse": r"(\d+\.\d+\.\d+\.\d+)",
    "ping_cmd": "ping -n {{count}} {{gateway}}",
    # Do not delete saved profiles: Windows has no password-less
    # `add profile` (it needs an XML with the WPA key), so a delete is
    # irreversible from this process.  Leave the host store untouched.
    "restore_competing": False,
    # Windows ping localises the loss word: English "(0% loss)",
    # Simplified Chinese "(0% 丢失)".  Match both; never fall back to
    # the mac-only "% packet loss" form.
    "ping_loss_parse": r"\((\d+(?:\.\d+)?)% ?(?:loss|丢失)\)",
    # M222: a visible SSID is not an association.  `show interfaces`
    # reports the CURRENT profile; its SSID line is language-neutral.
    "connected_ssid_cmd": "netsh wlan show interfaces",
    "connected_ssid_parse": r"^\s*SSID\s*:\s*(\S.*)$",
}
#: Bluetooth: Windows has NO built-in classic-BT RSSI / A2DP CLI.  There
#: is deliberately NO BT command table for windows -
#: host_platform.bt_backend_cmds() raises PlatformBackendMissing with
#: user guidance through the existing fct_exec hint path (explicit
#: ERROR, never a silent PASS, never a traceback).  Decision recorded
#: in reports/m23_host_platform_acceptance.txt.


# ---------------------------------------------------------------------------
# fat.py Summary parsing (per-item report rows)
# ---------------------------------------------------------------------------
#: ANSI escape sequences in DUT console output (SGR colors, cursor ops
#: incl. clear-line [K, OSC strings) — stripped before matching/reporting
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*(?:\x07|\x1b\\)")

#: one fat.py Summary table row (ANSI stripped), e.g.
#: ``20      USB1_C / USB2_A U-disk read/write speed       FAIL          99.50s``
FAT_SUMMARY_ROW_RE = re.compile(
    r"^\s*(\d+)\s+(.+?)\s{2,}(PASS|FAIL|WARN|INFO|SKIP)\s+([\d.]+)s\s*$")


def strip_ansi(text: str) -> str:
    """Strip ANSI escape sequences and normalize \\r line ends to \\n."""
    return ANSI_RE.sub("", text).replace("\r\n", "\n").replace("\r", "\n")


def parse_fat_summary(text: str) -> list:
    """Parse a fat.py ``Summary:`` table into per-test rows.

    Returns ``[(index, name, status, duration), ...]`` (duration keeps
    its ``s`` suffix, status is PASS/FAIL/WARN/INFO/SKIP verbatim);
    empty when no Summary block is present.  Only lines after the LAST
    ``Summary:`` anchor are considered, so earlier chatter cannot
    produce phantom rows."""
    stripped = strip_ansi(text)
    anchor = stripped.rfind("Summary:")
    if anchor < 0:
        return []
    rows = []
    for line in stripped[anchor:].splitlines():
        m = FAT_SUMMARY_ROW_RE.match(line)
        if m:
            rows.append((int(m.group(1)), m.group(2).strip(),
                         m.group(3), m.group(4) + "s"))
    return rows


# ---------------------------------------------------------------------------
# console matching primitives (spec §4.1 / §4.2)
# ---------------------------------------------------------------------------
def match_expectation(text: str, expect_pass: str,
                      expect_fail: str,
                      expect_pass_is_regex: bool = False,
                      expect_fail_is_regex: bool = False,
                      case_sensitive: bool = True) -> tuple:
    """Judgement over the accumulated output (fail wins).

    Default: exact substring match. Set *_is_regex=True for regex mode.
    Set case_sensitive=False to ignore case (PASS = pass).
    Empty patterns mean "no opinion" (pass needs SOME output).
    Returns ``(verdict, detail)`` with verdict PASS/FAIL.
    """
    flags = 0 if case_sensitive else re.IGNORECASE
    text = normalize_console_text(text)

    def _matches(pattern: str, is_regex: bool, sample: str):
        if is_regex:
            return re.search(pattern, sample, flags)
        if case_sensitive:
            return pattern in sample
        return pattern.lower() in sample.lower()

    if expect_fail:
        m = _matches(expect_fail, expect_fail_is_regex, text)
        if m:
            hit = m.group(0) if expect_fail_is_regex else expect_fail
            return "FAIL", f"matched expect_fail '{hit}'"
    if expect_pass:
        m = _matches(expect_pass, expect_pass_is_regex, text)
        if m:
            hit = m.group(0) if expect_pass_is_regex else expect_pass
            return "PASS", f"matched '{hit}'"
        return "", ""
    return ("PASS", "output present") if text.strip() else ("", "")


def judge_capture(output: str, capture_expected: str = "",
                  capture_unexpected: str = "",
                  case_sensitive: bool = True,
                  expected_is_regex: bool = False,
                  unexpected_is_regex: bool = False) -> tuple:
    """Unified Capture verdict (m30) over the step's output.

    - Expected non-empty  -> output MUST contain it, else
      FAIL ("expected not found").
    - Unexpected non-empty -> output MUST NOT contain it, found =
      FAIL ("unexpected found").
    - BOTH filled -> both must hold for PASS; NEITHER -> no assertion
      (returns ``("", "")`` so the caller's send/op verdict decides).

    Returns ``(verdict, detail)`` with verdict PASS / FAIL / "".
    """
    text = normalize_console_text(output or "")
    if capture_expected and not _pattern_hit(
            capture_expected, expected_is_regex, case_sensitive, text):
        return "FAIL", "expected not found"
    if capture_unexpected and _pattern_hit(
            capture_unexpected, unexpected_is_regex, case_sensitive, text):
        return "FAIL", "unexpected found"
    if capture_expected or capture_unexpected:
        return "PASS", "capture conditions met"
    return "", ""


def capture_unified(serial, capture_expected: str, capture_unexpected: str,
                    expected_is_regex: bool, unexpected_is_regex: bool,
                    case_sensitive: bool, timeout: float,
                    history: str = "") -> tuple:
    """m30 unified capture window: early-exit on the first match.

    The window stops the moment ``capture_unexpected`` matches (FAIL
    wins over the expected pattern) or ``capture_expected`` matches
    (PASS); only a timeout with neither hit falls back to
    :func:`judge_capture` over the complete output, so "expected never
    appeared" still reports ``expected not found``.  Send rows pass
    ``history=""`` so only post-send bytes are judged; capture-only rows
    pass the session transcript.

    Returns ``(verdict, detail, output)``."""
    def _stop(text: str) -> str:
        if capture_unexpected and _pattern_hit(
                capture_unexpected, unexpected_is_regex, case_sensitive,
                text):
            return "FAIL"
        if capture_expected and _pattern_hit(
                capture_expected, expected_is_regex, case_sensitive, text):
            return "PASS"
        return ""

    status, text = _read_until(serial, _stop, timeout, history=history)
    if status == "TIMEOUT":
        verdict, detail = judge_capture(
            text, capture_expected, capture_unexpected,
            case_sensitive=case_sensitive,
            expected_is_regex=expected_is_regex,
            unexpected_is_regex=unexpected_is_regex)
        if verdict == "":
            return "PASS", "capture conditions met", text
        return verdict, detail, text
    if status == "FAIL":
        return "FAIL", "unexpected found", text
    return "PASS", "capture conditions met", text


def _write_console_line(serial, line: str) -> None:
    """Write one command line.  A line longer than 512 bytes is sent in
    256-byte chunks (short gap between) then a final newline, so a fast
    multi-line command cannot overflow the DUT tty canonical buffer
    (default 4096 bytes)."""
    payload = line.encode()
    if len(payload) > 512:
        for offset in range(0, len(payload), 256):
            serial.write(payload[offset:offset + 256])
            time.sleep(0.02)
        serial.write(b"\n")
    else:
        serial.write(payload + b"\n")


def console_send_and_expect(serial, cmd: str, expect_pass: str,
                            expect_fail: str, timeout: float,
                            expect_pass_is_regex: bool = False,
                            expect_fail_is_regex: bool = False,
                            case_sensitive: bool = True,
                            inter_command_delay_ms: float = 50.0,
                            verify_echo: bool = False) -> tuple:
    """Send one or more commands (multi-line = sequential sends) over
    the console, then judge the reply stream.

    Behavior:
    1. reset_input_buffer() BEFORE sending (stale output ignored)
    2. Split cmd by newlines, send each line sequentially (long lines
       are chunked to stay under the tty canonical buffer)
    3. ``inter_command_delay_ms`` is the gap between commands (50 ms
       default); when ``verify_echo`` is True the tty echo is read back
       (up to 256 bytes) before the next line is sent
    4. After ALL commands sent, read inside `timeout` and judge output
       with expect_pass / expect_fail (fail wins)
    5. On timeout return TIMEOUT (caller treats as FAIL) — station never hangs.

    Args:
        serial: pyserial-like (write / read / reset_input_buffer).
        inter_command_delay_ms: gap between consecutive sends.
        verify_echo: read back the echo after each line before the next.

    Returns:
        ``(verdict, text)`` — verdict in PASS / FAIL / TIMEOUT.
    """
    serial.reset_input_buffer()
    # send all lines sequentially
    lines = [l for l in cmd.splitlines() if l.strip()]
    for line in lines:
        _write_console_line(serial, line)
        time.sleep(inter_command_delay_ms / 1000.0)
        if verify_echo:
            # drain the tty echo before the next line so a fast burst
            # cannot overflow the canonical buffer
            serial.read(256)
    # now judge the accumulated output within timeout
    start = time.time()
    buffer = b""
    while time.time() - start < max(timeout, 0.1):
        chunk = serial.read(4096)
        if chunk:
            buffer += chunk
            text = strip_sent_echo(
                buffer.decode("utf-8", errors="replace"), lines)
            verdict, _ = match_expectation(
                text, expect_pass, expect_fail,
                expect_pass_is_regex, expect_fail_is_regex,
                case_sensitive)
            if verdict:
                return verdict, text
        time.sleep(0.05)
    return "TIMEOUT", strip_sent_echo(
        buffer.decode("utf-8", errors="replace"), lines)


def _pattern_hit(pattern: str, is_regex: bool, case_sensitive: bool,
                 text: str) -> bool:
    """True if pattern matches text (regex or exact substring)."""
    if not pattern:
        return False
    text = normalize_console_text(text)
    if is_regex:
        flags = 0 if case_sensitive else re.IGNORECASE
        return re.search(pattern, text, flags) is not None
    if case_sensitive:
        return pattern in text
    return pattern.lower() in text.lower()


def _read_until(serial, stop_fn, timeout: float,
                history: str = "") -> tuple:
    """Drain the console into a buffer until stop_fn(text)->True or
    timeout. Returns (status, text): status is whatever stop_fn returns
    truthy-as (a non-empty string verdict), else 'TIMEOUT'.  `history`
    is prior session output prepended to the judgement text (the stop
    function sees history + fresh bytes)."""
    start = time.time()
    buffer = history.encode("utf-8", errors="replace")
    while time.time() - start < max(timeout, 0.1):
        chunk = serial.read(4096)
        if chunk:
            buffer += chunk
        # judge on every pass: a history-only match (no fresh bytes)
        # must return immediately
        text = buffer.decode("utf-8", errors="replace")
        verdict = stop_fn(text)
        if verdict:
            return verdict, text
        time.sleep(0.05)
    return "TIMEOUT", buffer.decode("utf-8", errors="replace")


def wait_stage(serial, pattern: str, is_regex: bool, case_sensitive: bool,
               timeout: float, history: str = "") -> tuple:
    """Wait stage: block until `pattern` appears or timeout.

    Used to find the right moment to send (e.g. a login prompt). The
    prompt is static (printed once), so do NOT reset the buffer here:
    a prompt already present must match immediately. Send resets the
    buffer before writing. `history` is prior session output (see
    FctTestRunner._con_hist): a prompt consumed by an earlier row's
    capture still matches here, mirroring the GUI accumulated-buffer
    semantics. Returns ('PASS', text) on hit,
    ('TIMEOUT', text) on timeout."""
    def _stop(text):
        return "PASS" if _pattern_hit(pattern, is_regex,
                                      case_sensitive, text) else ""
    return _read_until(serial, _stop, timeout, history=history)


def send_stage(serial, cmd: str, timeout: float) -> tuple:
    """Send stage: send each non-empty line (newline auto-appended).

    A normal write returns immediately. The timeout guards against a
    stuck serial / dead DUT blocking the write. Returns ('PASS','') on
    success, ('FAIL', detail) if the write cannot complete.
    """
    lines = cmd.splitlines()
    if not lines:
        # empty command: send a single newline (e.g. blank password)
        lines = [""]
    old_wto = getattr(serial, "write_timeout", None)
    try:
        if hasattr(serial, "write_timeout"):
            serial.write_timeout = max(timeout, 0.1)
        # clear stale bytes once, BEFORE writing: the command echo and
        # its result that arrive after this are what Capture judges
        if hasattr(serial, "reset_input_buffer"):
            serial.reset_input_buffer()
        for line in lines:
            serial.write((line + "\n").encode())
            time.sleep(0.05)
        if hasattr(serial, "flush"):
            serial.flush()
        return "PASS", ""
    except Exception as e:  # serial write timeout / port gone / DUT dead
        return "FAIL", f"send error: {e}"
    finally:
        if hasattr(serial, "write_timeout"):
            serial.write_timeout = old_wto


def capture_stage(serial, pattern: str, end_line: str, expected: bool,
                  is_regex: bool, case_sensitive: bool,
                  timeout: float, forbid: str = "",
                  history: str = "") -> tuple:
    """Capture stage: judge the output after commands were sent.

    expected=True  : pattern found = PASS; end_line reached without
                     pattern = FAIL; timeout = FAIL.
    expected=False : pattern found = FAIL; end_line reached without
                     pattern = PASS; timeout without end_line = FAIL
                     (or PASS if no end_line is defined AND the DUT
                     actually produced output in this window).
    `forbid` is an optional negative keyword that fails immediately
    whenever it appears (legacy expect_fail alongside a positive).
    `history` is prior session output prepended to the judgement text
    (capture-only rows look back at the whole transcript — "from the
    console start to the End Line"); send rows pass "" so ONLY bytes
    received after the send-time buffer reset are judged.
    Reverse validation: a window with ZERO received bytes (dead DUT /
    dead link) always FAILs — silence can never satisfy a capture.
    """
    def _stop(text):
        if forbid and _pattern_hit(forbid, is_regex, case_sensitive, text):
            return "FAIL"
        found = _pattern_hit(pattern, is_regex, case_sensitive, text)
        ended = _pattern_hit(end_line, is_regex, case_sensitive, text) \
            if end_line else False
        if expected:
            if found:
                return "PASS"
            if ended:
                return "FAIL"
        else:
            if found:
                return "FAIL"
            if ended:
                return "PASS"
        return ""

    verdict, text = _read_until(serial, _stop, timeout, history=history)
    fresh = text[len(history):] if history and text.startswith(history) \
        else text
    if verdict == "TIMEOUT":
        if not text.strip():
            # nothing received at all (dead DUT / dead link): FAIL
            # regardless of expected / end_line — silence is no evidence
            return "FAIL", "no console output (DUT unresponsive?)"
        if not expected and not end_line:
            # no end line defined: survived the whole window without the
            # unwanted message -> PASS, but ONLY when the DUT actually
            # spoke in this window (fresh bytes, not stale history)
            if fresh.strip() \
                    and not _pattern_hit(pattern, is_regex, case_sensitive,
                                         text) \
                    and not (forbid and _pattern_hit(forbid, is_regex,
                                                     case_sensitive, text)):
                return "PASS", text
            return "FAIL", "no console output in capture window"
    return verdict, text



def host_bt_address(host_runner=None) -> str:
    """The host PC's own Bluetooth address; empty when not determinable.

    M216: delegates to the platform-aware ``host_bt_identity`` (macOS
    ``system_profiler``, Windows WinRT), so a Windows station no longer
    returns an empty address on every BT L2CAP row.  ``host_runner`` is
    kept for callers that still pass it; the identity probe owns its
    own host command runner.
    """
    try:
        from .host_platform import host_bt_identity
        return host_bt_identity()[1]
    except Exception:                     # noqa: BLE001 - best effort
        return ""


def _console_probe(serial, cmd: str, expect: str, timeout: float):
    """Console probe whose `expect` is always a REGEX (RSSI/ping/iperf/
    l2ping summaries are parsed by the caller)."""
    return console_send_and_expect(serial, cmd, expect, "", timeout,
                                   expect_pass_is_regex=True)


def dut_wifi_ping(serial, gateway: str, count: int,
                  loss_max: float, interface: str = "") -> tuple:
    """DUT-side ping of the gateway: PASS when packet loss <= loss_max.

    ``interface`` (e.g. "mlan0") forces the source interface so the
    ping provably traverses the Wi-Fi link the FCT steps depend on."""
    iface = f"-I {interface} " if interface else ""
    verdict, text = _console_probe(
        serial, f"ping {iface}-c {count} {gateway}",
        r"\d+ (?:packets )?received, [\d.]+% packet loss", count + 10.0)
    m = re.search(r"(\d+) (?:packets )?received, ([\d.]+)% packet loss",
                  text)
    if not m:
        # m119: no ping summary = the command never reported anything
        # (console/bench problem), not a DUT defect
        return "ERROR", ("no ping summary (console did not answer)"
                         if verdict == "TIMEOUT" else "no ping summary")
    received, loss = int(m.group(1)), float(m.group(2))
    ok = received == count and loss <= loss_max
    return ("PASS" if ok else "FAIL",
            f"loss {loss}% ({received}/{count}) vs max {loss_max}%")


def dut_default_gateway(serial) -> str:
    """DUT default gateway (= the hotspot AP) via ``ip route``."""
    try:
        _, text = _console_probe(serial, "ip route | grep default",
                                 r"default via \S+", 8.0)
        m = re.search(r"default via (\d+\.\d+\.\d+\.\d+)", text)
        return m.group(1) if m else ""
    except Exception:
        return ""


#: M226: iperf3 ``-J`` pretty-prints the JSON over many lines; the root
#: object closes with a brace at column 0.  Waiting for ``"sum_received"``
#: alone stopped the capture at the KEY, before its bitrate and the
#: closing braces arrived, so ``json.loads`` always failed and a healthy
#: 178 Mbps link was reported as "no iperf measurement".
IPERF3_DONE_RE = r"(?m)^\}$"

#: M227: C0 bytes the serial transport injects into otherwise valid JSON.
#: Tab (0x09) and newline (0x0a) are legal JSON whitespace and excluded.
_JSON_CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f]")


def _repair_console_json(blob: str) -> str:
    """M228: drop a replayed partial line from a serial-captured JSON.

    The console layer can deliver a line fragment twice at a 4 KB read
    boundary ("cookie" followed by the real "cookie": "…"), which makes
    an otherwise complete iperf3 block unparseable.  In pretty-printed
    JSON a line only ever ends with ``,`` ``{`` ``[`` ``:`` or a closing
    bracket; a line that is a strict prefix of the next one and ends
    with none of those is that replay, not content.
    """
    out: list = []
    for line in blob.split("\n"):
        if out:
            prev = out[-1].rstrip()
            cur = line.rstrip()
            if (prev and cur and cur.lstrip().startswith(prev.lstrip())
                    and not prev.lstrip().startswith(("}", "]"))
                    and not cur.lstrip().startswith(("}", "]"))
                    and not prev.lstrip().endswith(",")):
                out[-1] = line
                continue
        out.append(line)
    return "\n".join(out)


def dut_wifi_iperf(serial, tool: str, server_ip: str, min_mbps: float,
                   duration: int = 10) -> tuple:
    """DUT-side iperf (client -> host PC server).

    m119: the verdict needs a REAL measurement, not a text match.
    iperf3 runs with ``-J`` and the receiver bitrate is read from the
    JSON (``end.sum_received.bits_per_second``); a text summary is only
    the fallback and only when its receiver line carries real transfer.
    Returns three states:

    * ``PASS``  measured >= min_mbps
    * ``FAIL``  measured < min_mbps            (DUT problem)
    * ``ERROR`` no measurement at all          (platform/bench problem)
    """
    if tool == "iperf3":
        # m119: NO `-O`/omit - the DUT's iperf 3.16 hangs forever with
        # `-O 1 -J` (measured: RC=124, JSON error "interrupt - the
        # client has terminated"), which is the tool, not the DUT.
        cmd = f"iperf3 -c {server_ip} -p 5201 -t {duration} -J"
        expect = IPERF3_DONE_RE
    else:                                   # iperf2
        cmd = f"iperf -c {server_ip} -t {duration} -i 1"
        expect = r"\d+\.\d+\s+[MG]bits/sec"
    verdict, text = _console_probe(serial, cmd, expect,
                                   duration + 25.0)
    if verdict == "TIMEOUT":
        # never leave the client on the tty: it would swallow the next
        # row's command (m119: observed 186 s after a failed connect)
        _interrupt_console(serial)
    mbps = _parse_iperf_mbps(text)
    if mbps is None:
        return "ERROR", (f"no iperf measurement (server {server_ip}:5201 "
                         "unreachable) - Check: host iperf3 server is "
                         "running/allowed through Windows firewall, host "
                         "LAN IP is on the router subnet, and DUT Wi-Fi "
                         "is connected")
    if mbps <= 0.0:
        return "ERROR", (f"iperf measured {mbps:.1f} Mbps - the server "
                         "moved no bytes (wedged server or dead link) - "
                         "Check: restart iperf3 server, ping gateway from "
                         "DUT, and confirm host firewall allows TCP 5201")
    ok = mbps >= min_mbps
    detail = f"{mbps:.1f} Mbps vs min {min_mbps} Mbps"
    if not ok:
        detail += (" - Check: DUT is close to the AP with good RSSI, no "
                   "other heavy Wi-Fi traffic on the same channel, and "
                   "iperf3 runs on host LAN/Wi-Fi adapter")
    return ("PASS" if ok else "FAIL", detail)


def _interrupt_console(serial, settle_s: float = 0.6) -> None:
    """Send Ctrl-C and drain, so a hung client cannot own the tty."""
    try:
        serial.write(b"\x03")
        time.sleep(settle_s)
        serial.read(8192)
    except Exception:                     # noqa: BLE001 - best effort
        pass


def _parse_iperf_mbps(text: str):
    """Receiver bitrate from an iperf3 ``-J`` JSON block or, failing
    that, from a text summary whose receiver line moved real bytes.

    Returns ``None`` when the stream carries no measurement - the m119
    rule: a limit echoed by the DUT's own checklist ("Minimum throughput
    per direction: 100.0 Mbits/sec") is never a measurement."""
    import json
    text = normalize_console_text(text or "")
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        # M227: the serial line inserts stray C0 control bytes (backspace
        # and escape noise land inside "system_info" on the real rack).
        # JSON forbids raw control characters inside strings, so a
        # measured 205 Mbps block failed json.loads and the row reported
        # "no iperf measurement".  Tabs/newlines are legal JSON
        # whitespace and stay; every other C0 byte is transport noise.
        blob = _repair_console_json(_JSON_CTRL_RE.sub(
            "", text[start:end + 1]))
        try:
            doc = json.loads(blob)
        except ValueError:
            doc = None
        if isinstance(doc, dict):
            end_info = doc.get("end") or {}
            recv = end_info.get("sum_received") or {}
            bps = recv.get("bits_per_second")
            if isinstance(bps, (int, float)) and bps > 0:
                return float(bps) / 1e6
            err = doc.get("error")
            if err:
                return None
    # text fallback: only a receiver line with a non-zero transfer
    for line in text.split("\n"):
        if "receiver" not in line:
            continue
        m = re.match(
            r"\s*\[\s*\d+\]\s+\S+-\S+\s+sec\s+"
            r"([\d.]+)\s+(Bytes|KBytes|MBytes|GBytes)\s+"
            r"([\d.]+)\s+([MG])bits/sec", line)
        if not m:
            continue
        transfer = float(m.group(1))
        unit = m.group(2)
        if unit != "Bytes":
            transfer *= 1000.0
        if transfer <= 0:
            continue
        mbps = float(m.group(3)) * (1000.0 if m.group(4).upper() == "G"
                                    else 1.0)
        return mbps
    return None


def dut_bt_l2ping(serial, host_runner, count: int) -> tuple:
    """Bluetooth data-transfer proof: L2CAP echo ping from the DUT to
    the HOST PC's Bluetooth adapter (real payload echoed both ways).
    PASS when 0% loss (all pings answered)."""
    addr = host_bt_address(host_runner)
    if not addr:
        return "ERROR", ("BT_L2CAP_UNCONFIGURED (host Bluetooth address "
                         "not found - open the Host PC Bluetooth adapter "
                         "and retry)")
    # M216: one console round-trip tells a missing bluez tool apart from
    # a real DUT L2CAP failure.  The guard never hides the l2ping summary.
    verdict, text = _console_probe(
        serial,
        f"command -v l2ping >/dev/null 2>&1 || "
        f"{{ echo BT_L2CAP_TOOL_MISSING; exit 0; }}; "
        f"l2ping -c {count} {addr}",
        r"(BT_L2CAP_TOOL_MISSING|\d+ sent, \d+ received, [\d.]+% loss)",
        count * 3.0 + 10.0)
    if "BT_L2CAP_TOOL_MISSING" in text:
        return "ERROR", ("BT_L2CAP_TOOL_MISSING (l2ping not found on the "
                         "DUT - install bluez tools or disable the BT "
                         "L2CAP row for this product)")
    m = re.search(r"(\d+) sent, (\d+) received, ([\d.]+)% loss", text)
    if not m:
        # m119: no l2ping summary = the command never reported anything
        return "ERROR", ("no l2ping summary (console did not answer)"
                         if verdict == "TIMEOUT"
                         else f"no l2ping summary (host {addr})")
    sent, received, loss = (int(m.group(1)), int(m.group(2)),
                            float(m.group(3)))
    ok = received == sent == count and loss == 0.0
    detail = f"l2ping {addr}: {received}/{sent}, {loss}% loss"
    if not ok:
        detail += (" - Check: host Bluetooth adapter address is correct "
                   "(Host PC Bluetooth), DUT Bluetooth is powered and "
                   "pairable/connectable, and devices are within range")
    return ("PASS" if ok else "FAIL", detail)


class ConsoleSerialShim:
    """Adapts a ConsoleBufferChannel to the pyserial-like interface
    (write / read / reset_input_buffer) the dut_* helpers expect."""

    def __init__(self, channel) -> None:
        self._ch = channel
        self._buf = b""

    def reset_input_buffer(self) -> None:
        self._buf = b""

    def write(self, data) -> int:
        self._ch.write(data)
        return len(data)

    def read(self, n: int = 4096) -> bytes:
        lines = self._ch.read_lines(max_lines=500)
        if lines:
            self._buf += ("\n".join(lines) + "\n").encode()
        out, self._buf = self._buf[:n], self._buf[n:]
        return out


# ---------------------------------------------------------------------------
# the orchestrator
# ---------------------------------------------------------------------------
class FctStepResult:
    """One executed FCT step (report row)."""

    #: verdicts that do NOT fail the unit: fat.py Summary rows carry
    #: their real status (INFO/WARN/SKIP) but only FAIL/TIMEOUT/ERROR
    #: count as failures
    NON_FAIL = ("PASS", "INFO", "SKIP", "WARN")

    def __init__(self, name: str, verdict: str, detail: str = "",
                 duration: float = 0.0) -> None:
        self.name = name
        self.verdict = verdict          # PASS / FAIL / TIMEOUT / ERROR
                                        # / INFO / WARN / SKIP (summary rows)
        self.detail = detail
        self.duration = float(duration)  # step wall time, seconds

    @property
    def passed(self) -> bool:
        return self.verdict in self.NON_FAIL


class FctTestRunner:
    """Executes one FCT cycle from an :class:`FctTestConfig`."""

    def __init__(self, config: FctTestConfig, log_sink=None,
                 station_id: str = "", user: str = "") -> None:
        self.cfg = config
        self._log = log_sink or (lambda _m: None)
        self.station_id = station_id
        self.user = user
        # Session transcript of console output (capture-only rows look
        # back through it: "capture from the console start to the
        # End Line", e.g. the fat.py Summary printed inside an earlier
        # row's read window).
        self._con_hist = ""
        # Fresh window: bytes RECEIVED SINCE THE LAST SEND.  A WAIT
        # stage judges only this window, so a prompt that appeared
        # BEFORE the previous command was sent (session history /
        # stale OS buffer) can never satisfy it — a recurring prompt
        # must appear AGAIN after the previous send.  This is what
        # keeps the sequence synchronous with the DUT (no row can run
        # ahead of the previous command's completion) and what makes a
        # dead DUT fail its WAIT instead of sailing through on stale
        # matches.  send_stage resets the OS input buffer at the send
        # moment; the window here restarts at the same point.
        self._cycle = ""
        # {{token}} -> deployment value (set fresh in run(); empty here so
        # _render is safe before a run starts)
        self._cmd_vars: dict = {}

    def _note_fresh(self, text: str, history_len: int = 0) -> None:
        """Record freshly-received console bytes into the session
        transcript and the current fresh window (`text` is
        `history + fresh`; only the tail beyond `history_len` is
        new)."""
        fresh = text[history_len:] if history_len < len(text) else ""
        if not fresh:
            return
        self._con_hist = (self._con_hist + fresh)[-65536:]
        self._cycle = (self._cycle + fresh)[-65536:]

    def _identity(self) -> str:
        return f"[{self.station_id}] [{self.user}]"

    def log(self, message: str) -> None:
        self._log(f"{self._identity()} {message}")

    def _render(self, text: str) -> str:
        """Substitute ``{{token}}`` placeholders in a console send / SFTP
        path with the static run variables resolved at run start.

        The table is shared with the production ``fct_exec`` path and
        contains the Equipment / YAML values (Host IP, AP SSID/password,
        DUT Bluetooth name, Host Bluetooth address, and the read-only
        aliases).  Dynamic per-DUT values are intentionally not part of
        this table yet.
        """
        return render_variables(text, getattr(self, "_cmd_vars", {}))

    # ---------------------------------------------------------- console
    def run_console(self, serial) -> list:
        """Run console test commands.

        Each ConsoleCommand is a Wait -> Send -> Capture pipeline with
        every stage independently enabled. Any stage failure (incl.
        timeout) retries the whole command up to cmd.retries times, then
        FAILs and stops. SFTP rows (sftp_put/sftp_get) run over the SSH
        channel and bypass Wait/Capture. A parse_summary capture row
        expands the captured fat.py Summary table into one FctStepResult
        per test line (appended right after the row itself).
        """
        results: list = []
        c = self.cfg.console
        # M33 / M35 / M36: a Flash_GUI or Delay row never touches the DUT
        # console, so it runs even when no serial port is bound.  There is
        # no console master switch any more - the bound port decides.
        console_ready = serial is not None
        for cmd in c.test_commands:
            if (not console_ready
                    and getattr(cmd, "kind", "") not in ("flash_gui",
                                                         "delay")):
                continue
            if not getattr(cmd, "enabled", True):
                self.log(f"console '{cmd.name}' [skip] -> SKIP (disabled)")
                continue
            t0 = time.time()
            verdict, detail, stage, extras = \
                self._run_one_command(serial, cmd)
            label = cmd.name or cmd.send or cmd.expect_pass or "console"
            results.append(FctStepResult(label, verdict, detail,
                                         duration=time.time() - t0))
            results.extend(extras)
            self.log(f"console '{label}' [{stage}] -> {verdict} {detail}")
            for extra in extras:
                self.log(f"  summary row '{extra.name}' -> {extra.verdict}")
            if verdict != "PASS":
                return results  # stop the whole sequence on failure
        return results

    def _run_message_row(self, serial, cmd) -> tuple:
        """Console-domain operator dialog row (kind == "message").

        Phase 1 (user direction 2026-10-18): WAIT the expected console
        message (``expect_pass``).  Phase 2: the dialog answer drives
        the console - MessageOKtoConsole only acks (no command, PASS),
        MessageYesNotoConsole sends send_yes / send_no (PASS either
        way), MessageGoStoptoConsole GO sends send_yes (PASS, run
        continues) and STOP sends send_no (FAIL, the sequence stops).
        A wait or answer timeout FAILs (and stops the run).
        Returns (verdict, detail)."""
        ask = getattr(self, "_human_confirm", None)
        if not callable(ask):
            return "ERROR", "no confirm hook bound"
        if cmd.wait_enabled and cmd.expect_pass:
            verdict, text = wait_stage(
                serial, cmd.expect_pass, cmd.expect_pass_is_regex,
                cmd.case_sensitive, cmd.wait_timeout,
                history=self._cycle)
            self._note_fresh(text or "", len(self._cycle))
            if verdict != "PASS":
                return "FAIL", f"wait timeout, no '{cmd.expect_pass}'"
        answer = ask(cmd.confirm_message or cmd.name or "Confirm?")
        style = cmd.dialog_style or "ok"
        if style == "ok":
            return "PASS", "operator acknowledged (OK)"
        if style == "yesno":
            payload = cmd.send_yes if answer else cmd.send_no
            if payload:
                send_stage(serial, payload, cmd.send_timeout)
            return "PASS", (f"operator answered "
                            f"{'Yes' if answer else 'No'}, "
                            f"sent '{payload}'")
        # gostop
        if not answer:
            if cmd.send_no:
                send_stage(serial, cmd.send_no, cmd.send_timeout)
            return "FAIL", "operator pressed STOP - run stops"
        if cmd.send_yes:
            send_stage(serial, cmd.send_yes, cmd.send_timeout)
        return "PASS", "operator pressed GO, run continues"

    def _run_flash_gui_row(self, cmd) -> tuple:
        """Flash_GUI row (M33): ensure the third-party flash GUI runs,
        then take the operator Go / Stop answer as the verdict.

        Go -> PASS and the run continues; Stop -> FAIL and the remaining
        console rows stop (the standard stop-chain semantics of
        run_console).  A missing GUI path is an honest FAIL.  An already
        running GUI is REUSED - it is never relaunched twice (user
        direction: one flash GUI instance per run)."""
        path = str(getattr(cmd, "flash_gui_path", "") or "").strip()
        if not path:
            return "FAIL", "Equipment has no Flash Tool Path configured"
        exe = os.path.basename(path)
        if _flash_gui_process_running(path):
            self.log(f"flash GUI '{exe}' already running - "
                     "reusing running GUI (no relaunch)")
        else:
            from .flash_tool import launch_tool_gui
            started, detail = launch_tool_gui(path)
            if not started:
                return "FAIL", f"flash GUI launch failed: {detail}"
            self.log(f"flash GUI '{exe}' {detail}")
        ask = getattr(self, "_human_confirm", None)
        if not callable(ask):
            return "FAIL", "no operator dialog available (headless)"
        message = flash_gui_message(cmd)
        if not ask(message):
            return "FAIL", "operator pressed STOP - run stops"
        return "PASS", "operator pressed GO - flash success"

    def _run_one_command(self, serial, cmd) -> tuple:
        """Run one ConsoleCommand with retry. Returns (verdict, detail,
        stage, extras) — extras are additional FctStepResult rows (the
        fat.py Summary expansion) appended after the main row."""
        # resolve {{token}} deployment placeholders (per-unit Wi-Fi
        # SSID/password, Host IP, BT address) once at row entry
        cmd.send = self._render(cmd.send)
        cmd.remote = self._render(cmd.remote)
        cmd.local = self._render(cmd.local)
        cmd.send_yes = self._render(cmd.send_yes)
        cmd.send_no = self._render(cmd.send_no)
        attempts = cmd.retries + 1
        last = ("FAIL", "not run", "?", [])
        for attempt in range(attempts):
            # Operator message rows (MessageOK / MessageYesNo /
            # MessageGoStop, user direction 2026-10-14): the operator
            # answer drives the console - OK only acks, YesNo sends
            # send_yes / send_no (PASS either way), GoStop GO sends
            # send_yes (PASS, run continues) and STOP sends send_no
            # (FAIL, the sequence stops).
            if cmd.kind == "delay":
                # M42: Delay is a plain fixed wait - no console / instrument
                # I/O and NO timeout of its own (never capped, never retried).
                wait_ms = max(0, int(getattr(cmd, "wait_ms", 1000) or 0))
                self.log(f"delay: waiting {wait_ms} ms")
                time.sleep(wait_ms / 1000.0)
                return "PASS", f"Done - waited {wait_ms} ms", "delay", []
            if cmd.kind == "flash_gui":
                # M33: launch / reuse the third-party flash GUI, then
                # take the operator Go / Stop answer as the verdict.
                # No console channel is involved, and a failure must
                # never be retried (that would relaunch the GUI).
                verdict, detail = self._run_flash_gui_row(cmd)
                return verdict, detail, "flash_gui", []
            if cmd.kind == "message":
                verdict, detail = self._run_message_row(serial, cmd)
                return verdict, detail, "message", []
            # SFTP rows: file transfer over the SSH channel only
            if cmd.kind in ("sftp_put", "sftp_get"):
                verdict, detail = self._run_sftp(serial, cmd)
                if verdict == "PASS":
                    return verdict, detail, "sftp", []
                last = (verdict, detail, "sftp", [])
                if attempt + 1 < attempts:
                    self.log(f"  retry sftp ({attempt + 1}/{cmd.retries})")
                continue
            # three-stage pipeline: Wait -> Send -> Capture
            verdict, detail, stage, extras = self._run_pipeline(serial, cmd)
            if verdict == "PASS":
                return verdict, detail, stage, extras
            last = (verdict, detail, stage, extras)
            if attempt + 1 < attempts:
                self.log(f"  retry {stage} ({attempt + 1}/{cmd.retries})")
        return last

    def _expand_fat_summary(self, text: str) -> tuple:
        """Parse a fat.py Summary table into per-item FctStepResult rows.

        The step row itself PASSes when the Summary was parsed (execution
        success — the per-item FAILs live in the expanded rows, so the
        sequence keeps running); it FAILs when no Summary is present."""
        rows = parse_fat_summary(text)
        if not rows:
            return "FAIL", "no fat.py Summary found in capture", []
        counts: dict = {}
        extras: list = []
        for idx, name, status, dur in rows:
            counts[status] = counts.get(status, 0) + 1
            try:
                seconds = float(dur[:-1])
            except ValueError:
                seconds = 0.0
            extras.append(FctStepResult(
                f"{idx}. {name}", status, f"{status} in {dur}",
                duration=seconds))
        detail = f"{len(rows)} items: " + ", ".join(
            f"{k} {v}" for k, v in sorted(counts.items()))
        # The row that carries parse_summary must run the suite ONCE: one
        # `fat.py` invocation prints one Summary table, every later FAT row
        # reads its own line out of it.  A plan that slipped back to
        # `--only-tests` per row prints one table per row, which shows up
        # here as several anchors in the same capture — keep the verdict
        # (the rows are still right) but say so in the step detail.
        tables = sum(1 for line in strip_ansi(text).splitlines()
                     if line.strip() == "Summary:")
        if tables > 1:
            detail += (f"; {tables} Summary tables in one capture - run the "
                       "suite once, not once per row")
        return "PASS", detail, extras

    def _run_pipeline(self, serial, cmd) -> tuple:
        """Wait -> Send -> Capture for one command. Returns (verdict,
        detail, stage, extras).

        Timing discipline (v1.0.2): the WAIT stage matches only the
        FRESH WINDOW — bytes received since the last SEND — so a
        recurring command prompt must appear AGAIN after the previous
        command was sent; stale prompts in the session history can
        never let a row run ahead.  The SEND stage resets the OS input
        buffer and restarts the window.  A CAPTURE stage on a send row
        judges only post-send bytes (the echo plus the command's
        output); a capture-only row looks back through the whole
        session transcript (console start -> End Line)."""
        # 1) WAIT (precondition to send, e.g. login prompt or the
        #    shell prompt that proves the PREVIOUS command finished) —
        #    matched against the fresh window only.
        if cmd.wait_enabled and cmd.expect_pass:
            verdict, text = wait_stage(
                serial, cmd.expect_pass, cmd.expect_pass_is_regex,
                cmd.case_sensitive, cmd.wait_timeout,
                history=self._cycle)
            self._note_fresh(text or "", len(self._cycle))
            if verdict != "PASS":
                return "FAIL", f"wait timeout, no '{cmd.expect_pass}'", \
                    "wait", []
        # 1.5) CONFIRM (operator MessageYesNo between Wait and Send,
        # e.g. a fat.py question): No stops the unit with a FAIL and
        # nothing is sent to the DUT.
        if cmd.confirm_enabled:
            ask = getattr(self, "_human_confirm", None)
            if not callable(ask):
                return "ERROR", "no confirm hook bound", "confirm", []
            question = cmd.confirm_message or cmd.name or "Confirm?"
            if not ask(question):
                return "FAIL", "operator answered No", "confirm", []
        # 2) SEND (each line auto-newline; timeout guards a stuck link).
        # kind=send with an empty command still sends one newline
        # (e.g. blank password); a capture-only row sends nothing.
        sent = False
        if (cmd.send_enabled
                and cmd.kind not in ("sftp_put", "sftp_get")
                and (cmd.send or cmd.kind == "send")):
            verdict, detail = send_stage(serial, cmd.send, cmd.send_timeout)
            if verdict != "PASS":
                return "FAIL", detail, "send", []
            # the send-time reset_input_buffer() in send_stage starts a
            # new fresh window: only bytes received AFTER this point
            # (the echo and the command's own output) may satisfy the
            # capture below and any later WAIT stage
            self._cycle = ""
            sent = True
        # 3) CAPTURE (judge the resulting output within capture timeout)
        exp = getattr(cmd, "capture_expected", "") or ""
        unexp = getattr(cmd, "capture_unexpected", "") or ""
        want_capture = (cmd.capture_enabled and (
            exp or unexp or cmd.expect_fail or cmd.capture_forbid))
        if want_capture and (exp or unexp):
            # m30 unified Capture: judge the whole window with the new
            # expected / unexpected pair (legacy rows still take the
            # capture_stage path below).
            history = "" if sent else self._con_hist
            verdict, detail, text = capture_unified(
                serial, exp, unexp, cmd.expect_fail_is_regex,
                cmd.expect_fail_is_regex, cmd.case_sensitive, cmd.timeout,
                history=history)
            self._note_fresh(text or "", len(history))
            if verdict != "PASS":
                return "FAIL", detail, "capture", []
            if cmd.parse_summary:
                v, d, extras = self._expand_fat_summary(text or "")
                return v, d, "done", extras
            last = ""
            for ln in (text or "").splitlines():
                if ln.strip():
                    last = ln.replace("\r", "").strip()[:160]
            if last:
                return "PASS", last, "done", []
        elif want_capture:
            # legacy capture_stage path (unchanged behaviour)
            history = "" if sent else self._con_hist
            verdict, text = capture_stage(
                serial, cmd.expect_fail, cmd.capture_end_line,
                cmd.capture_is_expected, cmd.expect_fail_is_regex,
                cmd.case_sensitive, cmd.timeout,
                forbid=cmd.capture_forbid, history=history)
            self._note_fresh(text or "", len(history))
            if verdict == "TIMEOUT":
                return "FAIL", "capture timeout", "capture", []
            if verdict != "PASS":
                if (cmd.capture_forbid
                        and _pattern_hit(cmd.capture_forbid,
                                         cmd.expect_fail_is_regex,
                                         cmd.case_sensitive, text or "")):
                    return ("FAIL",
                            f"matched unwanted '{cmd.capture_forbid}'",
                            "capture", [])
                # keep capture_stage's own diagnosis (e.g. 'no console
                # output (DUT unresponsive?)' returned in place of the
                # text) when it carries one
                fail_detail = "capture condition not met"
                if (text or "").startswith("no console output"):
                    fail_detail = text.strip()
                return "FAIL", fail_detail, "capture", []
            if cmd.parse_summary:
                # expand the fat.py Summary table into per-item rows
                v, d, extras = self._expand_fat_summary(text or "")
                return v, d, "done", extras
            # keep the last output line as evidence - it flows into the
            # report/CSV "measured" column (e.g. 'Overall result: PASS')
            last = ""
            for ln in (text or "").splitlines():
                if ln.strip():
                    last = ln.replace("\r", "").strip()[:160]
            if last:
                return "PASS", last, "done", []
        return "PASS", "", "done", []

    def _run_sftp(self, channel, cmd) -> tuple:
        """sftp_put / sftp_get over an SSH channel exposing put_file /
        get_file."""
        try:
            if cmd.kind == "sftp_put":
                if not hasattr(channel, "put_file"):
                    return "FAIL", "channel has no SFTP put_file"
                channel.put_file(cmd.local, cmd.remote)
                return "PASS", f"put {cmd.local} -> {cmd.remote}"
            else:
                if not hasattr(channel, "get_file"):
                    return "FAIL", "channel has no SFTP get_file"
                channel.get_file(cmd.remote, cmd.local)
                return "PASS", f"get {cmd.remote} -> {cmd.local}"
        except Exception as e:
            return "FAIL", f"sftp error: {e}"

    def _wait_for(self, serial, pattern: str, timeout: float) -> tuple:
        """Legacy capture-only wait (kept for RF helpers)."""
        return wait_stage(serial, pattern, True, True, timeout)


    # -------------------------------------------------------------- RF
    def run_wifi(self, serial, host_runner) -> list:
        """Wi-Fi sub-tests (per-sub-test model). The DUT advertises the
        RF endpoint; the Host PC is the initiator.

        Scan/RSSI runs on both DUT kinds (host scan, or a DUT-console
        link read on a station-mode Linux DUT); Connect & Ping and iPerf
        are Linux only. Ping PASSes on >=1 reply; iperf on >= min Mbps."""
        results: list = []
        w = self.cfg.wifi
        if not w.any_enabled:
            return results
        from .rf_adapters import WifiAdapter

        def _adapter(runner_, cfg: dict):
            # m23: the backend key follows THIS platform (mac behaviour
            # is byte-identical - the mac table under the "mac" key)
            from .host_platform import platform_key, wifi_backend_cmds
            key = platform_key()
            return WifiAdapter(
                {"wifi": dict(cfg, cmds={key: wifi_backend_cmds()})},
                runner_)

        # 1) scan / RSSI
        if w.scan_enabled:
            if self.cfg.dut_type == "linux" and w.scan_via == "dut_console" \
                    and serial is not None:
                t0 = time.time()
                verdict, text = console_send_and_expect(
                    serial, f"iw dev {w.interface} link",
                    r"signal:\s*(-?[\d.]+)\s*dBm",
                    r"not connected|No station|Invalid",
                    float(w.scan_timeout),
                    expect_pass_is_regex=True,
                    expect_fail_is_regex=True)
                import re
                m = re.search(r"signal:\s*(-?[\d.]+)\s*dBm", text)
                if m:
                    rssi = float(m.group(1))
                    results.append(FctStepResult(
                        "Wi-Fi Scan / RSSI",
                        "PASS" if rssi >= w.host_rssi_min else "ERROR",
                        f"host RSSI {rssi} dBm vs station min "
                        f"{w.host_rssi_min} (station radio issue)",
                        duration=time.time() - t0))
                else:
                    results.append(FctStepResult(
                        "Wi-Fi Scan / RSSI", "FAIL",
                        "DUT Wi-Fi not connected / link info timeout",
                        duration=time.time() - t0))
            elif host_runner is not None:
                t0 = time.time()
                out = _adapter(host_runner, {
                    "mode": "rssi_only", "ssid": w.ap_ssid,
                    "expected_ssid": w.ap_ssid,
                    "rssi_min": w.host_rssi_min}).run_test()
                results.append(FctStepResult(
                    "Wi-Fi Scan / RSSI",
                    "PASS" if out["verdict"] == "Pass" else "FAIL",
                    str(out["items"]), duration=time.time() - t0))
            else:
                self.log("Wi-Fi scan skipped: no host runner bound")
        # 2) connect & ping (Linux only): 3 connectivity stages over the
        #    shared hotspot AP - Host->AP (host CLI), DUT->AP (gateway),
        #    DUT->Host (full path). Each stage is an independent verdict
        #    so a dead segment is pin-pointed (not a vague timeout).
        if w.ping_enabled and self.cfg.dut_type == "linux":
            host_ip = w.host_ip or host_lan_ip()
            ap_ip = w.ap_ip or dut_default_gateway(serial) or ""
            # stage 1 - Host PC -> AP (host CLI)
            t0 = time.time()
            if host_runner is None:
                self.log("Wi-Fi ping Host->AP skipped: no host runner")
            elif not ap_ip:
                results.append(FctStepResult(
                    "Wi-Fi Ping: Host -> AP", "FAIL",
                    "cannot determine AP/gateway IP",
                    duration=time.time() - t0))
            else:
                # M77-1/M221: platform-aware ping (Windows -n / else -c)
                # AND the backend's own loss token.  Windows localises
                # "loss" ("丢失" on a Chinese host); the generic English
                # regex silently fell back to 100% and failed a healthy
                # link.  A missing match still falls back to 100% -> FAIL.
                from .host_platform import ping_cmd, wifi_ping_loss_re
                loss_re = wifi_ping_loss_re()
                res = host_runner.run(
                    ping_cmd(ap_ip, w.ping_count),
                    regex_extracts={"loss_pct": loss_re},
                    timeout_s=max(w.ping_count + 15, 30))
                loss = float(res.items.get("loss_pct", "100"))
                results.append(FctStepResult(
                    "Wi-Fi Ping: Host -> AP",
                    "PASS" if loss < 100.0 else "FAIL",
                    f"loss {loss}% (host -> {ap_ip})",
                    duration=time.time() - t0))
            # stage 2 - DUT -> AP (gateway)
            if serial is not None and ap_ip:
                t0 = time.time()
                v, d = dut_wifi_ping(serial, ap_ip, w.ping_count, 0.0,
                                     interface=w.interface)
                results.append(FctStepResult(
                    "Wi-Fi Ping: DUT -> AP", v, d,
                    duration=time.time() - t0))
            # stage 3 - DUT -> AP -> Host PC (full path)
            if serial is not None and host_ip:
                t0 = time.time()
                v, d = dut_wifi_ping(serial, host_ip, w.ping_count, 0.0,
                                     interface=w.interface)
                results.append(FctStepResult(
                    "Wi-Fi Ping: DUT -> AP -> Host", v, d,
                    duration=time.time() - t0))
        # 3) iperf throughput (Linux only; host server / DUT client).
        #    A ping gate first proves the DUT <-> host path is alive
        #    (a dead Wi-Fi link is what silently stuck the throughput
        #    run), then the throughput test itself retries once.
        if w.iperf_enabled and self.cfg.dut_type == "linux" and serial:
            server_ip = w.host_ip or w.iperf_server_ip or host_lan_ip()
            if not server_ip:
                results.append(FctStepResult(
                    f"Wi-Fi iPerf ({w.iperf_tool})", "FAIL",
                    "cannot determine host server IP"))
            else:
                # connectivity gate: ping the host, 4 packets, 0% loss,
                # forced over mlan0; retry the gate once on failure
                gate = None
                for attempt in range(2):
                    gv, gd = dut_wifi_ping(
                        serial, server_ip, 4, 0.0, interface="mlan0")
                    self.log(f"iPerf ping gate "
                             f"(attempt {attempt + 1}/2): {gv} {gd}")
                    gate = (gv, gd)
                    if gv == "PASS":
                        break
                if gate[0] != "PASS":
                    results.append(FctStepResult(
                        f"Wi-Fi iPerf Throughput ({w.iperf_tool})", "FAIL",
                        f"pre-iperf ping gate failed: {gate[1]}"))
                else:
                    v = d = None
                    duration = 0.0
                    for attempt in range(2):
                        t0 = time.time()
                        v, d = dut_wifi_iperf(
                            serial, w.iperf_tool, server_ip,
                            w.iperf_min_mbps, w.iperf_duration)
                        duration = time.time() - t0
                        if v == "PASS":
                            break
                        if attempt == 0:
                            self.log(f"iPerf retry ({attempt + 1}/1): {d}")
                    results.append(FctStepResult(
                        f"Wi-Fi iPerf Throughput ({w.iperf_tool})", v, d,
                        duration=duration))
        return results

    # ------------------------------------------- M77-3 DUT-side BT judge
    def _bt_dut_cmd(self, serial, cmd: str, label: str,
                    timeout: float = 6.0) -> str:
        """Best-effort DUT console command output + one evidence line
        per received line (the DUT Report console log carries it)."""
        verdict, text = _console_probe(serial, cmd, r"__m77_never__",
                                       timeout)
        self.log(f"{label}: $ {cmd}")
        for line in [x.strip() for x in text.splitlines() if x.strip()][-8:]:
            self.log(f"{label}: {line}")
        return text

    def _bt_dut_pair(self, serial, b, label: str, timeout: float):
        """Adapter UP/RUNNING + an established link, judged on the DUT."""
        t0 = time.time()
        hci = self._bt_dut_cmd(serial, "hciconfig hci0", label, timeout)
        m = re.search(r"BD Address:\s*([0-9A-Fa-f:]{17})", hci)
        adapter_ok = bool(m) and any(
            "UP" in line and "RUNNING" in line for line in hci.splitlines())
        if not adapter_ok:
            return FctStepResult(
                label, "FAIL", "hciconfig hci0: adapter not UP/RUNNING",
                duration=time.time() - t0)
        info = self._bt_dut_cmd(serial, "bluetoothctl info", label, timeout)
        connected = "Connected: yes" in info
        paired_ok = ("Paired: yes" in info) or ("Paired:" not in info)
        detail = "link connected"
        link_ok = connected and paired_ok
        if not link_ok:
            con = self._bt_dut_cmd(serial, "hcitool con", label, timeout)
            link_ok = "ACL" in con
            if link_ok:
                detail = "link via hcitool con (ACL)"
        if not link_ok:
            first = next((ln for ln in info.splitlines() if ln.strip()),
                         "no link evidence")
            return FctStepResult(label, "FAIL",
                                 f"{detail or 'no link'}: {first.strip()}",
                                 duration=time.time() - t0)
        return FctStepResult(label, "PASS", detail,
                             duration=time.time() - t0)

    def _bt_dut_a2dp(self, serial, b, label: str, timeout: float):
        """An A2DP/Pulse sink on the DUT plus a connected link."""
        t0 = time.time()
        sinks = self._bt_dut_cmd(serial, "pactl list short sinks",
                                 label, timeout)
        if not re.search(r"\bsink\b", sinks, re.I) \
                or "not found" in sinks.lower():
            sinks = self._bt_dut_cmd(serial, "aplay -l", label, timeout)
        info = self._bt_dut_cmd(serial, "bluetoothctl info", label, timeout)
        sink_ok = bool(re.search(r"\bsink\b|a2dp|output", sinks, re.I)) \
            and "not found" not in sinks.lower()
        linked = "Connected: yes" in info
        if not sink_ok and not linked:
            return FctStepResult(
                label, "FAIL",
                "A2DP sink not observable on DUT: pactl/aplay unavailable",
                duration=time.time() - t0)
        if not sink_ok:
            return FctStepResult(label, "FAIL",
                                 "no A2DP/Pulse sink on the DUT",
                                 duration=time.time() - t0)
        if not linked:
            return FctStepResult(label, "FAIL",
                                 "bluetoothctl: no Connected: yes",
                                 duration=time.time() - t0)
        return FctStepResult(label, "PASS",
                             "A2DP sink present + link connected",
                             duration=time.time() - t0)

    def _bt_dut_rssi(self, serial, b, label: str, timeout: float):
        """Optional RSSI telemetry read on the DUT; unavailable -> SKIP."""
        t0 = time.time()
        text = self._bt_dut_cmd(serial, "hciconfig -a", label, timeout)
        m = re.search(r"RSSI return value:\s*(-?\d+)", text) \
            or re.search(r"RSSI:\s*(-?\d+)", text)
        if not m:
            self.log(f"{label}: SKIP - RSSI not available on the DUT")
            return FctStepResult(label, "SKIP",
                                 "RSSI not available on the DUT",
                                 duration=time.time() - t0)
        rssi = float(m.group(1))
        return FctStepResult(
            label, "PASS" if rssi >= b.dut_rssi_min else "FAIL",
            f"DUT RSSI {rssi} dBm vs min {b.dut_rssi_min}",
            duration=time.time() - t0)

    def _bt_dut_side(self, serial, mode: str, b, label: str,
                     timeout: float):
        if mode == "pair_connect":
            return self._bt_dut_pair(serial, b, label, timeout)
        if mode == "a2dp_sink":
            return self._bt_dut_a2dp(serial, b, label, timeout)
        return self._bt_dut_rssi(serial, b, label, timeout)

    def run_bluetooth(self, serial, host_runner, human_confirm=None) -> list:
        """Bluetooth sub-tests: RSSI (both DUT kinds), Pair & Connect and
        A2DP Tone/Music (Linux only), each through the B4 adapter."""
        results: list = []
        b = self.cfg.bluetooth
        if not b.any_enabled:
            return results
        if host_runner is None:
            self.log("Bluetooth skipped: no host runner bound")
            return results
        from .rf_adapters import BluetoothAdapter
        from .host_platform import platform_key
        # M77-3: Windows has no built-in classic-BT CLI - judge the rows
        # from DUT state over the serial console (macOS/Linux unchanged)
        dut_side = platform_key() == "windows" and serial is not None

        def _run(mode: str, label: str, timeout: float):
            if dut_side:
                results.append(self._bt_dut_side(
                    serial, mode, b, label, timeout))
                return
            t0 = time.time()
            # m23: platform-aware backend; Windows has no built-in
            # classic-BT CLI -> bt_backend_cmds() raises
            # PlatformBackendMissing -> explicit ERROR row (never a
            # silent PASS, never a traceback)
            from .host_platform import platform_key, bt_backend_cmds
            from .rf_adapters import PlatformBackendMissing
            try:
                key = platform_key()
                ad = BluetoothAdapter(
                    {"bluetooth": {
                        "mode": mode, "expected_name": b.expected_name,
                        "scan_retries": b.scan_retries,
                        "rssi_min": b.host_rssi_min,
                        "wav": b.test_tone,
                        "tone_start_s": float(b.tone_start_s),
                        "tone_end_s": float(b.tone_end_s),
                        "timeout_s": float(timeout),
                        "cmds": {key: bt_backend_cmds()}}},
                    host_runner, human_confirm=human_confirm)
                out = ad.run_test()
            except PlatformBackendMissing as exc:
                import sys as _sys
                hint = ("install a command-line scanner (e.g. "
                        "BluetoothCL) and add a 'windows' backend, or "
                        "run this Bluetooth step on macOS."
                        if _sys.platform == "win32" else
                        "configure a command backend for this platform.")
                self.log(f"{label} unavailable: {exc}")
                results.append(FctStepResult(
                    label, "ERROR", f"{exc} {hint}",
                    duration=time.time() - t0))
                return
            results.append(FctStepResult(
                label, "PASS" if out["verdict"] == "Pass" else "FAIL",
                str(out["items"]), duration=time.time() - t0))

        if b.rssi_enabled:
            _run("rssi_only", "Bluetooth RSSI", b.rssi_timeout)
        if self.cfg.dut_type == "linux":
            if b.pair_enabled:
                _run("pair_connect", "Bluetooth Pair & Connect",
                     b.pair_timeout)
                if b.l2ping_count > 0 and serial is not None:
                    t0 = time.time()
                    v, d = dut_bt_l2ping(serial, host_runner,
                                         b.l2ping_count)
                    results.append(FctStepResult(
                        f"BT L2CAP ping ({b.l2ping_count})", v, d,
                        duration=time.time() - t0))
            if b.tone_enabled:
                # M45: no Timeout row any more - the host commands get a
                # generous bound derived from the played segment.
                segment = max(0.0, float(b.tone_end_s) - float(b.tone_start_s))
                _run("a2dp_sink", "Bluetooth Tone / Music (A2DP)",
                     max(30.0, segment + 15.0))
        return results

    # ------------------------------------------------------------- full
    def run(self, serial, host_runner, human_confirm=None) -> dict:
        """One complete FCT cycle -> results + overall verdict."""
        self.log("FCT cycle start")
        # operator confirm hook, shared by the console Confirm stage and
        # the Bluetooth A2DP tone step (callable(question) -> bool)
        self._human_confirm = human_confirm
        # deployment values substituted into {{token}} placeholders in
        # console send / SFTP paths (per-site Wi-Fi SSID/password, Host
        # PC IP, DUT Bluetooth name/address) - resolved ONCE per cycle
        self._cmd_vars = _build_cmd_vars(self.cfg.wifi, self.cfg.bluetooth)
        results: list = []
        teardown_results: list = []
        try:
            results += self.run_console(serial)
            # DUT-side driver load goes over the CONSOLE (spec 3.2)
            # - only when not already a console test command (no
            # double execute)
            w = self.cfg.wifi
            console_cmds = {c.send
                            for c in self.cfg.console.test_commands}
            if (w.any_enabled and w.driver_load_cmd
                    and serial is not None
                    and w.driver_load_cmd not in console_cmds):
                t0 = time.time()
                verdict, text = console_send_and_expect(
                    serial, w.driver_load_cmd, r"RF drivers loaded OK",
                    r"FAILED", 15.0)
                results.append(FctStepResult(
                    f"Load RF drivers ({w.driver_load_cmd})",
                    "PASS" if verdict == "PASS" else "FAIL",
                    text.strip().splitlines()[-1][:120]
                    if text.strip() else "",
                    duration=time.time() - t0))
            results += self.run_wifi(serial, host_runner)
            results += self.run_bluetooth(serial, host_runner,
                                          human_confirm)
        finally:
            # --- post-RF teardown: ALWAYS run, even on abort/exception ---
            teardown_results = self._run_post_rf_commands(
                serial, host_runner)
        results += teardown_results
        overall = ("PASS" if results and all(r.passed for r in results)
                   else "FAIL")
        self.log(f"FCT cycle end -> {overall}")
        return {"results": results, "overall": overall,
                "report": self.report(results, overall)}

    # ------------------------------------------------ teardown guarantee
    def _run_post_rf_commands(self, serial, host_runner) -> list:
        """Execute cfg.console.post_rf_commands (serial + host CLI).

        Runs AFTER every FCT cycle — even if the main sequence aborted
        half-way through — so that DUT shutdown and host-side cleanup
        (e.g. stopping a background iperf3 server) cannot be skipped.
        Each row's FAILURE IS LOGGED BUT DOES NOT STOP the subsequent
        teardown rows (best-effort cleanup); the teardown results are
        appended to the main results list so the report reflects them."""
        results: list = []
        cmds = list(getattr(self.cfg.console, "post_rf_commands", []) or [])
        for cmd in cmds:
            if not getattr(cmd, "enabled", True):
                continue
            t0 = time.time()
            label = cmd.name or getattr(cmd, "send", None) \
                or getattr(cmd, "host_cmd", None) or "teardown"
            if cmd.kind == "host":
                verdict, detail = self._run_host_cli(cmd, host_runner)
                results.append(FctStepResult(
                    label, verdict, detail, duration=time.time() - t0))
                self.log(f"host cli: {label} -> {verdict} {detail}")
            else:
                verdict, detail, stage, extras = \
                    self._run_one_command(serial, cmd)
                results.append(FctStepResult(
                    label, verdict, detail, duration=time.time() - t0))
                results.extend(extras)
                self.log(f"console '{label}' [{stage}] -> {verdict} "
                         f"{detail}")
                for extra in extras:
                    self.log(f"  summary row '{extra.name}' -> "
                             f"{extra.verdict}")
        return results

    def _run_host_cli(self, cmd, host_runner) -> tuple[str, str]:
        """Run one Console_cli (host) command via HostCliRunner.

        m30: Console_cli is WINDOWS ONLY — the command line comes from
        ``cmd / params`` (host_cmd_windows, falling back to host_cmd for
        legacy files); there is no macOS/Linux branch.  A unified Capture
        (capture_expected / capture_unexpected) judges stdout+stderr.
        Returns ``(verdict, detail)``; never raises."""
        if host_runner is None:
            return "FAIL", "no host_runner available"
        line = (getattr(cmd, "host_cmd_windows", "")
                or getattr(cmd, "host_cmd", ""))
        if not line:
            return "FAIL", "empty host_cmd"
        try:
            outcome = host_runner.run(line)
            rc = getattr(outcome, "exit_code", -1)
            lines = getattr(outcome, "lines", []) or []
            output = "\n".join(str(l) for l in lines)
            detail = (getattr(outcome, "reason", "")
                      or "\n".join(lines[:3]))
            detail = str(detail).strip()[:200]
            exp = getattr(cmd, "capture_expected", "") or ""
            unexp = getattr(cmd, "capture_unexpected", "") or ""
            if exp or unexp:
                # M83/C6: the Console_cli editor exposes one Regex flag
                # per capture field - honour both here (no wait stage
                # exists on a host row, so expect_pass_is_regex is free).
                v, d = judge_capture(
                    output, exp, unexp,
                    case_sensitive=getattr(cmd, "case_sensitive", True),
                    expected_is_regex=getattr(
                        cmd, "expect_pass_is_regex", False),
                    unexpected_is_regex=getattr(
                        cmd, "expect_fail_is_regex", False))
                if v == "FAIL":
                    return "FAIL", d
                detail = d
            if rc != 0:
                return "FAIL", f"exit code {rc}" + \
                    (f": {detail}" if detail else "")
            return "PASS", detail
        except Exception as exc:               # noqa: BLE001
            return "FAIL", f"host cli exception: {exc}"

    # ----------------------------------------------------------- report
    def report(self, results: list, overall: str) -> str:
        """Plain-text report (spec §5.3 format)."""
        lines = [f"=== FCT Test Report ===",
                 f"Date: {datetime.now():%Y-%m-%d %H:%M:%S}"]
        for i, r in enumerate(results, 1):
            lines.append(f"{i}. {r.name}")
            lines.append(f"   - {r.detail} ..." if r.detail else
                         "   - (no detail)")
            lines.append(f"   Result: {r.verdict}")
        lines.append(f"Overall Result: {overall}")
        return "\n".join(lines)
