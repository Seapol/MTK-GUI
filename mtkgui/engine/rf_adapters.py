# -*- coding: utf-8 -*-
"""P3-B4 Modules D + E: Wi-Fi and Bluetooth RF adapters.

Both adapters are CONFIGURATION-DRIVEN: every host command template
lives in the product YAML under ``rf.wifi`` / ``rf.bluetooth`` and the
backend is selected by ``platform.system()`` (``mac`` on macOS,
``windows`` on Windows).  A backend with no real command set (Windows
placeholder ``_todo``) raises :class:`PlatformBackendMissing` - the
explicit-error red line, never a silent downgrade.

Modes (product YAML ``mode``):

Wi-Fi (host -> DUT):
  * ``full_stack`` - Full Stack Linux DUT: the host PC associates to the
    DUT AP, reads RSSI via ``system_profiler SPAirPortDataType`` (the
    ONLY reliable source on modern macOS; ``airport -I/-s`` and
    ``networksetup -getairportnetwork`` are deprecated/broken), pings the
    gateway (warm-up packets ignored), then runs iPerf with the HOST as
    the iperf server and the DUT as the iperf client; restores the
    competing networks afterwards.
  * ``rssi_only``  - Bare Metal/RTOS DUT: host-side scan + read RSSI by
    SSID, never associates, never pings (host -> DUT discovery only).

Bluetooth (host -> DUT):
  * ``a2dp_sink`` - Full Stack Linux DUT: the host is the A2DP SOURCE and
    the DUT is the A2DP SINK - blueutil inquiry -> connect ->
    is-connected -> RSSI (system_profiler SPBluetoothDataType) ->
    switch audio output -> play the configured wav segment ->
    disconnect.  M45: no automatic operator confirm (the "heard it"
    answer is the user's own Message row).
  * ``rssi_only`` - Bare Metal/RTOS DUT: host-side inquiry + RSSI by
    name only (host -> DUT discovery, no pairing or audio path).

All commands run through :class:`~mtkgui.engine.host_cli.HostCliRunner`
so EventLog identity, timeouts and keyword judging are uniform.
"""
from __future__ import annotations

import os
import platform as _platform
import time

#: YAML backend key per platform.system() value
_BACKEND_KEYS = {"Darwin": "mac", "Windows": "windows", "Linux": "linux"}


class PlatformBackendMissing(RuntimeError):
    """No usable command backend for this platform (explicit error)."""


def backend_key_for(system: str | None = None) -> str:
    """Map ``platform.system()`` to the YAML backend key."""
    return _BACKEND_KEYS.get(system or _platform.system(), "unknown")


def _backend_section(rf_cfg: dict, section: str,
                     key: str | None = None) -> dict:
    """Pick ``{section}.{backend_key}`` and reject placeholder / todo
    backends explicitly.  `key` overrides the platform mapping (unit
    tests: force the 'windows' backend)."""
    cmds = rf_cfg.get(section, {}).get("cmds", rf_cfg.get(section, {}))
    key = key or backend_key_for()
    backend = cmds.get(key)
    if not backend or backend.get("_todo") or not any(
            isinstance(v, str) for v in backend.values()):
        raise PlatformBackendMissing(
            f"rf.{section}: no usable '{key}' backend configured "
            "(explicit error, no silent downgrade)")
    return backend


class WifiAdapter:
    """Wi-Fi RF test adapter (P3-B4 Module D)."""

    section = "wifi"

    def __init__(self, rf_cfg: dict, runner) -> None:
        """`rf_cfg` = the whole ``rf:`` YAML node; `runner` = a
        HostCliRunner (identity / EventLog shared)."""
        cfg = rf_cfg.get("wifi", {})
        self.mode = cfg.get("mode", "rssi_only")
        self.expected_ssid = cfg.get("expected_ssid", "")
        self.ssid_password = cfg.get("password", "")
        # M162: the published v1.3.2 YAML names the AP as ``ap_ip``
        # (``fct_test_config.wifi.ap_ip`` and the step ``fct_rf.ap_ip``),
        # not ``gateway``.  Accept either - an explicit ``gateway`` wins,
        # ``ap_ip`` is the fallback, auto-discovery only when both absent.
        self.gateway = cfg.get("gateway") or cfg.get("ap_ip", "")
        self.rssi_min = int(cfg.get("rssi_min", -70))
        self.ping_count = int(cfg.get("ping_count", 20))
        self.warmup_packets = int(cfg.get("warmup_packets", 3))
        self.assoc_wait_s = float(cfg.get("assoc_wait_s", 8))
        self.run_iperf = bool(cfg.get("iperf3", False))
        # M78-1/D3: the iperf budget defaults to the ROW budget - the old
        # constant 60 s silently shadowed a short declared timeout.
        self.iperf_timeout_s = float(cfg.get("iperf_timeout_s")
                                     or cfg.get("timeout_s") or 60)
        self.timeout_s = float(cfg.get("timeout_s", 60))
        self.cmds = _backend_section(rf_cfg, "wifi")
        self._runner = runner
        self._competing: list = []       # recorded pre-test SSIDs

    # ------------------------------------------------------------ helpers
    def _run(self, template: str, params: dict | None = None, **kw):
        return self._runner.run(template, params or {},
                                timeout_s=kw.pop("timeout_s",
                                                 self.timeout_s),
                                **kw)

    def scan_rssi(self, target: str) -> tuple:
        """Scan for `target` (SSID or BT name); returns
        ``(rssi:int|None, raw_lines)``."""
        res = self._run(self.cmds["rssi_cmd"])
        pattern = self.cmds.get("rssi_parse",
                                r"Signal / Noise: (-?\d+) dBm")
        import re
        text = "\n".join(res.lines)
        blocks = text.split(target)
        rssi = None
        for block in blocks[1:]:         # first occurrence after name
            m = re.search(pattern, block)
            if m:
                rssi = self._normalize_rssi(m.group(1), pattern)
                break
        return rssi, res.lines

    def _normalize_rssi(self, raw, pattern: str = ""):
        """Return RSSI in dBm.  Windows netsh reports signal as 0-100%
        while the configured threshold is dBm; convert with the shared
        documented approximation (pct // 2 - 100)."""
        try:
            value = int(float(raw))
        except (TypeError, ValueError):
            return None
        if "%" in str(pattern) or self.cmds.get("rssi_is_percent"):
            from .host_platform import percent_to_rssi_dbm
            return int(percent_to_rssi_dbm(value))
        return value

    # ------------------------------------------------------------- full_stack
    def _record_competing(self):
        res = self._run(self.cmds["list_networks_cmd"])
        self._competing = self._parse_competing(res.lines)

    def _parse_competing(self, lines: list[str]) -> list[str]:
        """Parse the REAL competing SSIDs from a ``list_networks`` dump.

        M162: the old filter treated EVERY line as an SSID, so a Windows
        ``netsh wlan show networks`` dump (headers, "SSID <n> :",
        "Authentication", "Encryption" rows) yielded dozens of bogus
        "SSIDs" and the adapter issued a delete + re-add for each.  The
        backend now declares ``list_networks_parse`` and only genuine
        records survive; the list is deduped and capped.
        """
        import re
        parser = self.cmds.get("list_networks_parse", "")
        records: list[str] = []
        if parser == "netsh":
            # Windows: "SSID <n> : <name>" lines only
            for raw in lines:
                m = re.match(r"\s*SSID\s+\d+\s*:\s*(\S.*)", raw, re.I)
                if m and m.group(1).strip():
                    records.append(m.group(1).strip())
        elif parser == "preferred":
            # macOS ``networksetup -listpreferredwirelessnetworks en0``:
            # a header ("Preferred networks on en0:") then one SSID/line
            for raw in lines:
                text = raw.strip()
                if not text or "preferred networks on" in text.lower():
                    continue
                records.append(text)
        else:
            # legacy backend without a parser: keep the historic filter
            records = [ln for ln in lines if ln.strip()
                       and "network" not in ln.lower()
                       and "en0" not in ln.lower()]
        # dedupe, drop the DUT itself, cap the restore list (a real
        # station never needs to re-add hundreds of neighbours)
        out: list[str] = []
        for ssid in records:
            ssid = ssid.strip()
            if not ssid or ssid == self.expected_ssid or ssid in out:
                continue
            out.append(ssid)
            if len(out) >= 20:
                break
        return out

    def _restore_competing(self):
        """Re-add the pre-test networks.  NOTE (macOS 15 verified):
        re-adding a WPA network without its password fails (error
        -3905) - a failure is logged as a warning, NOT raised; macOS
        auto-rejoins known networks on its own (verified: the station
        rejoined the home AP right after removal)."""
        for ssid in self._competing:
            res = self._run(self.cmds["add_network_cmd"],
                            {"ssid": ssid.strip()})
            if res.exit_code != 0:
                self._runner._log(
                    f"[{self._runner.station_id}] [{self._runner.user}] "
                    f"wifi restore warning: could not re-add "
                    f"'{ssid.strip()}' (needs its password; macOS "
                    "auto-rejoin covers this)")

    def _ping_gateway(self) -> dict:
        res = self._run(
            self.cmds["ping_cmd"],
            {"gateway": self.gateway, "count": self.ping_count},
            regex_extracts={"loss_pct": self.cmds.get(
                # mac: "% packet loss"; Windows: "(N% loss)" or
                # "(N% 丢失)" on a Simplified-Chinese host.
                "ping_loss_parse",
                r"(\d+(?:\.\d+)?)%\s*(?:packet loss|loss|丢失)")},
            # 20 packets take ~20 s on a healthy link; leave room for
            # DNS/ARP warm-up and a slow first reply.
            timeout_s=max(self.ping_count * 2, 60))
        loss = float(res.items.get("loss_pct", "100"))
        return {"loss_pct": loss, "verdict": res.verdict,
                "exit_code": res.exit_code}

    def _wait_gateway_ready(self, seconds: float = 20.0) -> None:
        """M224: `netsh wlan connect` returns before the data path is
        usable.  A 20-packet ping started immediately then reports 100%
        loss although the link is fine seconds later.  Probe the gateway
        with a 2-packet ping until at least one reply arrives."""
        if not self.gateway:
            return
        deadline = time.monotonic() + max(float(seconds), 0.0)
        while True:
            res = self._run(
                self.cmds["ping_cmd"], {"gateway": self.gateway,
                                        "count": 2},
                regex_extracts={"loss_pct": self.cmds.get(
                    "ping_loss_parse",
                    r"(\d+(?:\.\d+)?)%\s*(?:packet loss|loss|丢失)")},
                timeout_s=10)
            try:
                loss = float(res.items.get("loss_pct", "100"))
            except (TypeError, ValueError):
                loss = 100.0
            if loss < 100.0 or time.monotonic() >= deadline:
                return
            time.sleep(2)

    def _iperf3(self, dut_ip: str) -> dict | None:
        """Optional iperf3 throughput step (cmds key ``iperf_cmd``,
        enabled by the ``iperf3: true`` config flag).  Throughput is
        parsed from the RECEIVER summary line (``iperf_parse``;
        iperf3 auto-scales the unit, so M/Gbits/sec are normalised to
        Mbits/sec).  Informational - it does not gate the verdict
        (RSSI + ping loss remain the gate)."""
        if not self.run_iperf or "iperf_cmd" not in self.cmds:
            return None
        import re
        res = self._run(self.cmds["iperf_cmd"], {"ip": dut_ip},
                        timeout_s=self.iperf_timeout_s)
        m = re.search(self.cmds.get(
            "iperf_parse",
            r"([\d.]+)\s+([MG])bits/sec\s+(?:\d+\s+\S+\s+)?receiver"),
            "\n".join(res.lines))
        throughput = None
        if m:
            val = float(m.group(1))
            if m.group(2).upper() == "G":
                val *= 1000.0
            throughput = f"{val:.1f}"
        return {"throughput": throughput, "verdict": res.verdict}

    def _discover_gateway(self, fallback: str) -> str:
        """Optional gateway auto-discovery (cmds key ``gateway_cmd`` +
        ``gateway_parse`` regex, e.g. ``route -n get default``).  Falls
        back to the configured value when the key is absent.

        M162: an explicit ``gateway`` / ``ap_ip`` WINS - discovery runs
        only when both are absent (a configured AP must never be
        silently replaced by the host's default route)."""
        if fallback or "gateway_cmd" not in self.cmds:
            return fallback
        res = self._run(self.cmds["gateway_cmd"], timeout_s=15,
                        regex_extracts={"gw": self.cmds.get(
                            "gateway_parse", r"gateway:\s+(\S+)")})
        return res.items.get("gw") or fallback

    def _connection(self) -> tuple:
        """(SSID, RSSI, lines) the host is ACTUALLY associated to (M222).

        A neighbourhood scan lists every visible SSID, so the target
        appearing there is not proof of association.  When the backend
        declares ``connected_ssid_cmd`` (Windows: ``netsh wlan show
        interfaces``), this is the authoritative source; the same dump
        also carries the signal percentage.
        """
        cmd = self.cmds.get("connected_ssid_cmd")
        if not cmd:
            return None, None, []
        res = self._run(cmd, timeout_s=10)
        import re
        text = "\n".join(res.lines)
        pattern = self.cmds.get("connected_ssid_parse",
                                r"^\s*SSID\s*:\s*(\S.*)$")
        m = re.search(pattern, text, re.M)
        ssid = m.group(1).strip() if m else ""
        rssi = None
        rssi_pattern = self.cmds.get("rssi_parse",
                                     r"Signal\s*:\s*(\d+)%")
        rm = re.search(rssi_pattern, text)
        if rm:
            rssi = self._normalize_rssi(rm.group(1), rssi_pattern)
        return ssid, rssi, res.lines

    def _connected_ssid(self) -> str | None:
        """The current association SSID, or None if unsupported."""
        if not self.cmds.get("connected_ssid_cmd"):
            return None
        return self._connection()[0]

    def _wait_associated(self, ssid: str, password: str) -> tuple:
        """Send connect, then POLL until the host reports the target as
        its CURRENT association.  One reconnect is re-issued at the
        halfway point.  Bounded by assoc_wait_s (min 8s).

        M222: a visible SSID is not an association.  When the backend
        exposes the current association, use that authoritative source
        instead of a neighbourhood scan (which can also miss a hidden
        or just-associated SSID).  Without the key, keep scan-only.
        """
        deadline = time.monotonic() + max(self.assoc_wait_s, 8)
        half = time.monotonic() + max(self.assoc_wait_s, 8) / 2
        reconnected = False
        use_current = bool(self.cmds.get("connected_ssid_cmd"))
        rssi, lines = None, []
        while True:
            time.sleep(2)
            if use_current:
                current, rssi, lines = self._connection()
                if current == ssid:
                    if rssi is None:
                        # Some localized Windows builds omit the
                        # Signal/Rssi fields from `show interfaces`.
                        # Fall back to the scan dump for the percentage.
                        scan_rssi, scan_lines = self.scan_rssi(ssid)
                        if scan_rssi is not None:
                            rssi, lines = scan_rssi, scan_lines
                    return rssi, lines
            else:
                rssi, lines = self.scan_rssi(ssid)
                if rssi is not None:
                    return rssi, lines
            now = time.monotonic()
            if now >= deadline:
                return None, lines
            if now >= half and not reconnected:
                reconnected = True
                self._run(self.cmds["connect_cmd"],
                          {"ssid": ssid, "password": password})

    # --------------------------------------------------------------- public
    def run_test(self, test_vars: dict | None = None) -> dict:
        """Execute the configured mode; returns a report dict with
        ``verdict`` / ``items`` / ``lines``."""
        tv = dict(test_vars or {})
        ssid = tv.get("ssid", self.expected_ssid)
        password = tv.get("password", self.ssid_password)
        # run-time overrides feed back into self so _ping_gateway and
        # the helpers always see the SAME values this run used
        if tv.get("gateway") or tv.get("ap_ip"):
            self.gateway = tv.get("gateway") or tv.get("ap_ip")
        items: dict = {}

        if self.mode == "rssi_only":
            rssi, lines = self.scan_rssi(ssid)
            verdict = ("Pass" if rssi is not None
                       and rssi >= self.rssi_min else "Fail")
            if rssi is not None:
                items["rssi"] = rssi
            return {"verdict": verdict, "items": items, "lines": lines}

        # ---- full_stack -------------------------------------------------
        # A backend that cannot re-add a saved profile MUST NOT delete
        # one.  Windows ``netsh wlan add profile`` needs an XML file
        # (and the WPA key), so the old delete-everything approach
        # destroyed the station's saved networks.  ``restore_competing:
        # false`` keeps the host profile store untouched.
        self._competing = []
        if self.cmds.get("restore_competing", True):
            self._record_competing()
            for other in self._competing:
                self._run(self.cmds["remove_network_cmd"], {"ssid":
                           other.strip()})
        try:
            self._run(self.cmds["connect_cmd"],
                      {"ssid": ssid, "password": password})
            rssi, lines = self._wait_associated(ssid, password)
            if rssi is not None:
                items["rssi"] = rssi
            self.gateway = self._discover_gateway(self.gateway)
            self._wait_gateway_ready()
            ping = self._ping_gateway()
            items["loss_pct"] = ping["loss_pct"]
            iperf = self._iperf3(tv.get("dut_ip", ""))
            if iperf and iperf.get("throughput"):
                items["throughput"] = iperf["throughput"]
            ok = (rssi is not None and rssi >= self.rssi_min
                  and ping["loss_pct"] <= 5.0)
            verdict = "Pass" if ok else "Fail"
        finally:
            self._restore_competing()                 # always restore
        return {"verdict": verdict, "items": items, "lines": lines}


class BluetoothAdapter:
    """Bluetooth RF test adapter (P3-B4 Module E)."""

    section = "bluetooth"

    def __init__(self, rf_cfg: dict, runner, human_confirm=None) -> None:
        cfg = rf_cfg.get("bluetooth", {})
        self.mode = cfg.get("mode", "rssi_only")
        self.expected_name = cfg.get("expected_name", "")
        self.scan_retries = int(cfg.get("scan_retries", 3))
        self.rssi_min = int(cfg.get("rssi_min", -70))
        self.scan_s = int(cfg.get("scan_s", 10))
        self.timeout_s = float(cfg.get("timeout_s", 30))
        # M45: the played segment is a Start/End range on the wav; the
        # adapter trims it and hands the host player ONLY that segment.
        self.tone_path = cfg.get("wav", cfg.get(
            "test_tone", "resources/tones/tone_1khz_6s.wav"))
        self.tone_start_s = float(cfg.get("tone_start_s", 0) or 0)
        self.tone_end_s = float(cfg.get("tone_end_s", 0) or 0)
        self.cmds = _backend_section(rf_cfg, "bluetooth")
        self._runner = runner
        #: kept for API compatibility (fct_test_runner still passes it);
        #: M45 retired the automatic tone confirm - the operator owns it.
        self._confirm = human_confirm
        self._addr: str = ""

    def _run(self, template: str, params: dict | None = None, **kw):
        return self._runner.run(template, params or {},
                                timeout_s=kw.pop("timeout_s",
                                                 self.timeout_s),
                                **kw)

    # ------------------------------------------------------------ helpers
    def _scan_find(self, name: str) -> tuple:
        """Inquiry and match the DUT by name; returns
        ``(address|None, rssi|None, lines)``.

        Classic-Bluetooth discovery is probabilistic: a discoverable DUT
        can be missed inside one inquiry window. Retry up to
        ``scan_retries`` extra rounds before giving up."""
        import re
        addr_pattern = self.cmds.get(
            "addr_parse", r"([0-9a-fA-F:-]{17})\s")
        rssi_pattern = self.cmds.get("rssi_parse", r"(-?\d+)\s*dBm")
        all_lines: list = []
        for attempt in range(max(1, self.scan_retries + 1)):
            res = self._run(self.cmds["scan_cmd"],
                            {"seconds": self.scan_s},
                            timeout_s=self.scan_s + 10)
            addr = None
            rssi = None
            for line in res.lines:
                if name in line:
                    m = re.search(addr_pattern, line)
                    if m:
                        addr = m.group(1).lower().replace("-", ":")
                    r = re.search(rssi_pattern, line)
                    if r:
                        rssi = int(r.group(1))
                    break
            if addr is not None:
                return addr, rssi, res.lines
            all_lines.extend(res.lines)
            all_lines.append(f"[bt] inquiry {attempt + 1}: "
                             f"'{name}' not found, retrying")
        return None, None, all_lines

    # --------------------------------------------------------------- public
    def run_test(self, test_vars: dict | None = None) -> dict:
        tv = dict(test_vars or {})
        name = tv.get("name", self.expected_name)
        items: dict = {}
        addr, rssi, lines = self._scan_find(name)
        if rssi is not None:
            items["rssi"] = rssi

        if self.mode == "rssi_only":
            if rssi is None:
                # inquiry lines may carry no RSSI (blueutil) - fall back
                # to the RSSI source (system_profiler shows RSSI for
                # paired/discoverable classic devices)
                rssi = self._read_rssi(addr or name)
            # rssi_only verdict = DISCOVERY of the expected device; the
            # RSSI gates only when the platform exposes one (macOS does
            # not expose RSSI for unpaired discoverable devices)
            if rssi is not None:
                ok = rssi >= self.rssi_min
            else:
                ok = addr is not None or name.lower() in \
                    "\n".join(lines).lower()
            if rssi is not None:
                items["rssi"] = rssi
            return {"verdict": "Pass" if ok else "Fail",
                    "items": items, "lines": lines}

        # ---- pair_connect / a2dp_sink -----------------------------------
        # Pair/tone prove connectivity/audio, not discovery (the RSSI step
        # already did a real inquiry).
        if not addr:
            return {"verdict": "Fail",
                    "items": items,
                    "lines": lines + ["[bt] DUT not found in inquiry"]}

        self._run(self.cmds["connect_cmd"], {"addr": addr})
        verify = self._run(self.cmds["verify_cmd"], {"addr": addr})
        connected = verify.exit_code == 0
        if connected:
            items["connected"] = 1
            rssi = self._read_rssi(addr)
            if rssi is not None:
                items["rssi"] = rssi
            verdict = "Fail"
            if (rssi is None or rssi >= self.rssi_min):
                if self.mode == "pair_connect":
                    # connect + verify only - no audio, no operator step
                    verdict = "Pass"
                elif self.mode == "a2dp_sink":
                    # M45: switch audio to the DUT and play ONLY the
                    # configured Start..End segment.  There is NO automatic
                    # operator confirm any more - the "heard it" answer is
                    # the user's own MessageYesNoToConsole row, so the
                    # verdict here is the proven A2DP link (+ the tonal
                    # playback the host actually performed).
                    self._run(self.cmds["audio_switch_cmd"],
                              {"name": name})
                    tone_path, tone_s = self._tone_segment()
                    played = 1
                    if tone_path:
                        res = self._run(self.cmds["tone_cmd"],
                                        {"tone": tone_path,
                                         "duration": int(round(tone_s))})
                        played = 1 if res.exit_code == 0 else 0
                        if tone_path != self.tone_path:
                            try:               # trimmed temp segment
                                os.unlink(tone_path)
                            except OSError:
                                pass
                    items["tone_played"] = played
                    verdict = "Pass" if played else "Fail"
        else:
            verdict = "Fail"
            items["connected"] = 0
        self._run(self.cmds["disconnect_cmd"], {"addr": addr})
        return {"verdict": verdict, "items": items, "lines": lines}

    def _read_rssi(self, addr: str) -> int | None:
        res = self._run(self.cmds["rssi_cmd"])
        import re
        pattern = self.cmds.get("rssi_parse", r"(-?\d+)\s*dBm")
        text = "\n".join(res.lines)
        low = text.lower()
        if (addr and addr in low) or self.expected_name in text:
            m = re.search(pattern, text)
            if m:
                return int(m.group(1))
        return None

    def _tone_segment(self) -> tuple[str, float]:
        """Resolve the configured Start..End segment of the wav.

        Returns ``(path, seconds)``.  A segment covering the whole file
        plays the original path; a sub-range is trimmed to a temp wav
        (the caller deletes it right after the playback command).  An
        unreadable wav falls back to the configured range so the host
        player still receives an explicit command (never a silent skip).
        """
        from .wav_util import trim_wav, wav_duration_s
        start = max(0.0, self.tone_start_s)
        total = wav_duration_s(self.tone_path)
        if total is not None:
            end = min(self.tone_end_s or total, total)
            if end <= start:
                end = total
            seconds = max(0.1, end - start)
            if start > 0.0 or end < total:
                trimmed = trim_wav(self.tone_path, start, end)
                if trimmed:
                    return trimmed, seconds
            return self.tone_path, seconds
        seconds = max(0.1, (self.tone_end_s - start)
                      if self.tone_end_s > start else 6.0)
        return self.tone_path, seconds
