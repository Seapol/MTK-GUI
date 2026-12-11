# -*- coding: utf-8 -*-
"""P3-B4 Module C: generic Host PC CLI executor.

EVERY host-side command (RF CLI, flashing CLI, environment probes)
goes through :class:`HostCliRunner` so execution control and judging
are uniform:

* command templates with ``{{placeholder}}`` parameters injected from
  the YAML config / channel allocation / test variables;
* working directory, extra environment variables, timeout (seconds)
  with a forced kill on overrun;
* stdout / stderr separated, exit code captured;
* keyword judging (Pass/Success -> pass, Fail/Error -> fail) plus
  optional regex extraction of measured values (RSSI, throughput,
  versions, serial numbers) into report items;
* configurable JOINT judgement: ``require_exit_zero`` means the
  verdict is pass only when the exit code is 0 AND no negative
  keyword appears;
* one EventLog line per command carrying ``[Station ID] [User]``.

UI-free and hardware-free: commands run only when the caller invokes
:py:meth:`HostCliRunner.run`.
"""
from __future__ import annotations

import os
import re
import subprocess
import threading
import time

#: positive keywords - any one of these in the output means "pass"
PASS_KEYWORDS = ("Pass", "Success")
#: negative keywords - any one of these means "fail" (negative wins)
FAIL_KEYWORDS = ("Fail", "Error")
#: line prefix recorded when a command is killed on timeout
TIMEOUT_MARK = "[host_cli] timeout"


class HostCliError(RuntimeError):
    """The command template is malformed / placeholders unresolved."""


def decode_output(raw: bytes, fallback: str | None = None) -> str:
    """Decode one command-output line without assuming a single codec.

    Localized Windows console tools are inconsistent: ``netsh`` emits
    UTF-8 on this host while ``ping`` emits the OEM code page (936 on a
    Simplified-Chinese machine).  The GUI process runs in UTF-8 mode, so
    the old ``text=True`` pipe decoded ping output as UTF-8 and turned
    ``丢失`` into replacement characters, which silently broke every
    loss-percent regex.  Try UTF-8 first (scripts, netsh), then the OEM
    code page (ping/ipconfig and the rest of the console tools).
    """
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    encoding = fallback or ("oem" if os.name == "nt" else "")
    if encoding:
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            pass
    return raw.decode("utf-8", errors="replace")


def render_template(template: str, params: dict) -> str:
    """Substitute ``{{name}}`` placeholders from `params`.

    Unknown placeholders raise :class:`HostCliError` (explicit, never
    silently left in the command line).
    """
    def _sub(match):
        name = match.group(1).strip()
        if name not in params:
            raise HostCliError(
                f"unresolved placeholder '{{{{{name}}}}}' in command "
                f"template: {template}")
        return str(params[name])

    return re.sub(r"\{\{(\w+)\}\}", _sub, template)


def judge_keywords(lines, require_exit_zero: bool = False,
                   exit_code: int = 0) -> tuple:
    """Joint verdict (negative wins, same policy as fct_exec).

    Returns ``(verdict, reason)`` with verdict in ``"Pass"|"Fail"``.
    With ``require_exit_zero`` a non-zero exit code alone fails even
    without a negative keyword in the output.
    """
    text = "\n".join(lines)
    for kw in FAIL_KEYWORDS:
        if kw in text:
            return "Fail", f"negative keyword '{kw}'"
    if require_exit_zero and exit_code != 0:
        return "Fail", f"exit code {exit_code} != 0"
    for kw in PASS_KEYWORDS:
        if kw in text:
            return "Pass", f"positive keyword '{kw}'"
    # no keyword at all: fall back to the exit code
    if require_exit_zero or exit_code == 0:
        return "Pass", "exit code 0 (no keywords)"
    return "Fail", f"exit code {exit_code} (no keywords)"


def extract_items(lines, regex_extracts: dict) -> dict:
    """Run named regexes over the output; first match wins per name.

    ``regex_extracts`` maps item name -> regex string (group 1 is the
    captured value).  Returns ``{name: value}`` for report items;
    unmatched names are simply absent.
    """
    text = "\n".join(lines)
    items: dict = {}
    for name, pattern in (regex_extracts or {}).items():
        match = re.search(pattern, text)
        if match:
            items[name] = match.group(1) if match.groups() else match.group(0)
    return items


class HostCliResult:
    """One executed command: lines, exit code, elapsed, verdict, items."""

    def __init__(self, command: str, lines: list, exit_code: int,
                 elapsed_s: float, verdict: str, reason: str,
                 items: dict) -> None:
        self.command = command
        self.lines = lines
        self.exit_code = exit_code
        self.elapsed_s = elapsed_s
        self.verdict = verdict
        self.reason = reason
        self.items = items


class HostCliRunner:
    """Uniform host-side command executor (P3-B4 Module C)."""

    def __init__(self, log_sink=None, station_id: str = "",
                 user: str = "") -> None:
        """`log_sink` receives one EventLog string per command (the
        GUI runner passes its ``_log``); identity fields travel with
        every line per the global red line."""
        self._log = log_sink or (lambda _msg: None)
        self.station_id = station_id
        self.user = user

    def _identity(self) -> str:
        return f"[{self.station_id}] [{self.user}]"

    def run(self, template: str, params: dict | None = None,
            timeout_s: float = 30.0, cwd: str = "",
            env_extra: dict | None = None,
            regex_extracts: dict | None = None,
            require_exit_zero: bool = False,
            split_stderr: bool = True,
            idle_timeout: bool = False) -> HostCliResult:
        """Render, execute and judge one command template.

        ``idle_timeout`` switches the timeout from total wall time to
        "no new output for timeout_s": a chatty command may run as long
        as it keeps printing; a silent command is killed after the
        configured idle window.  This is the Firmware Flash CLI mode;
        ordinary commands keep the historical total-time timeout.
        """
        command = render_template(template, params or {})
        env = None
        if env_extra:
            env = dict(os.environ)
            env.update({str(k): str(v) for k, v in env_extra.items()})

        proc = subprocess.Popen(
            command, shell=True, cwd=cwd or None, env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE if split_stderr
            else subprocess.STDOUT)

        lines: list = []
        err_lines: list = []
        start = time.monotonic()
        last_output = [start]
        # collector threads: both pipes are read concurrently so a
        # chatty stderr can never deadlock against stdout polling
        out = proc.stdout
        err = proc.stderr

        def _pump(stream, sink, prefix=""):
            for raw in stream:
                line = decode_output(raw)
                sink.append(f"{prefix}{line.rstrip(chr(13) + chr(10))}"
                            if prefix else line.rstrip("\r\n"))

        def _pump_chars(stream, sink, prefix=""):
            """Idle mode: update the clock on every character."""
            buf = b""
            while True:
                char = stream.read(1)
                if not char:
                    break
                last_output[0] = time.monotonic()
                if char == b"\n":
                    line = decode_output(buf)
                    sink.append(f"{prefix}{line}" if prefix else line)
                    buf = b""
                elif char != b"\r":
                    buf += char
            if buf:
                line = decode_output(buf)
                sink.append(f"{prefix}{line}" if prefix else line)

        pump = _pump_chars if idle_timeout else _pump
        t_out = threading.Thread(target=pump, args=(out, lines),
                                 daemon=True)
        t_err = (threading.Thread(
            target=pump, args=(err, err_lines, "[stderr] "))
            if err is not None else None)
        t_out.start()
        if t_err:
            t_err.start()

        killed = False
        idle_killed = False
        if idle_timeout:
            idle_s = max(float(timeout_s or 60.0), 0.1)
            while proc.poll() is None:
                if time.monotonic() - last_output[0] >= idle_s:
                    proc.kill()
                    proc.wait()
                    killed = True
                    idle_killed = True
                    break
                time.sleep(0.05)
        else:
            try:
                proc.wait(timeout=max(timeout_s, 0.1))
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                killed = True
        t_out.join(2.0)
        if t_err:
            t_err.join(2.0)
        lines.extend(err_lines)
        if idle_killed:
            lines.append(f"{TIMEOUT_MARK} after {idle_s:g}s without output")
        elif killed:
            lines.append(f"{TIMEOUT_MARK} after {timeout_s}s")
        exit_code = proc.returncode if proc.returncode is not None else -1
        elapsed = time.monotonic() - start

        verdict, reason = judge_keywords(
            lines, require_exit_zero=require_exit_zero,
            exit_code=exit_code)
        if killed:
            reason = (f"CLI idle timeout: no output for {idle_s:g}s"
                      if idle_killed
                      else f"timeout after {timeout_s}s")
            verdict = "Fail"
        items = extract_items(lines, regex_extracts)
        self._log(
            f"{self._identity()} host_cli: {command} | "
            f"{elapsed:.2f}s exit={exit_code} -> {verdict} ({reason})")
        return HostCliResult(command, lines, exit_code, elapsed,
                             verdict, reason, items)

    @staticmethod
    def _read_available(stream) -> list:
        """Read whatever stderr bytes are buffered right now."""
        out: list = []
        try:
            while True:
                line = stream.readline()
                if not line:
                    break
                out.append(str(line).rstrip("\r\n"))
        except (ValueError, OSError):
            pass
        return out
