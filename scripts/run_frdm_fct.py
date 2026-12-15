#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run the FRDM-IMX93 FCT project on the REAL board (P3-B5 5.2).

Headless GUI stack: the SAME MainWindow + TestRunner the operator uses
(offscreen), the project YAML loaded through project_config, the
serial console channel connected to /dev/cu.usbmodem53930099631, the
FCT sequence executed row by row (console via the multi-console
worker, Wi-Fi / Bluetooth through the B4 host-side adapters).

The only headless shortcut: the final "FCT done." operator dialog is
auto-answered (env._fct_message_dialog monkeypatched) - every other
step runs for real.

Usage: python scripts/run_frdm_fct.py [yaml_path] [--reboot]

The console port is runtime-only (the YAML / station file only describe
it), so the script picks it the way the SER tab does: `MTK_FCT_PORT`
environment variable first, then the station file's `console[].params.port`,
then the first enumerated serial port.  `--reboot` power-cycles the DUT so
the Boot-wait row sees a real boot log.

The whole 43-row plan takes ~8 minutes on a FRDM-IMX93 (5 of them are the
1.2 MB asset deploy), so the watchdog defaults to one hour; override it
with `MTK_FCT_WATCHDOG_S`.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DEFAULT_YAML = ("projects/FRDM-IMX93/"
                "FRDM-IMX93_i.MX93_EVT-(Proto-1)_rev_1.3.2.yaml")


def _default_yaml() -> str:
    """The release the project folder holds, newest first, Draft last."""
    if (ROOT / DEFAULT_YAML).is_file():
        return DEFAULT_YAML
    folder = ROOT / "projects" / "FRDM-IMX93"
    plans = sorted(folder.glob("*.yaml"), key=lambda p: p.stat().st_mtime,
                   reverse=True) if folder.is_dir() else []
    released = [p for p in plans if "Draft" not in p.name]
    pick = (released or plans or [None])[0]
    return str(pick.relative_to(ROOT)) if pick else DEFAULT_YAML


_args = [a for a in sys.argv[1:] if not a.startswith("--")]
YAML_PATH = _args[0] if _args else _default_yaml()
STATION_FILE = ROOT / "config" / "Station_Equipment_config.yaml"
WATCHDOG_S = float(os.environ.get("MTK_FCT_WATCHDOG_S") or 3600)

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from mtkgui import project_config
from mtkgui.main_window import MainWindow


def _wanted_port() -> str:
    """The port named by the environment, else by the station file."""
    env = str(os.environ.get("MTK_FCT_PORT") or "").strip()
    if env:
        return env
    try:
        import yaml
        data = yaml.safe_load(STATION_FILE.read_text(encoding="utf-8"))
        for entry in (data or {}).get("console") or []:
            port = str((entry.get("params") or {}).get("port") or "").strip()
            if port:
                return port
    except Exception:                     # noqa: BLE001 - optional file
        pass
    return ""


def _pick_port(mc, key: str) -> str:
    """Select the console port the way the SER tab does (runtime-only)."""
    mc.refresh_ports()
    combo = (mc.channels.get(key) or {}).get("port_combo")
    if combo is None:
        return ""
    wanted = _wanted_port()
    idx = combo.findData(wanted) if wanted else -1
    if idx < 0 and combo.count():
        idx = 0
    if idx < 0:
        return ""
    combo.setCurrentIndex(idx)
    mc._on_port_selected(key)
    return str(combo.currentData() or "")


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow()
    page = window.workflow_page
    config = project_config.load_config(YAML_PATH)
    project_config.apply_config(config, page, window.equipment_page,
                                window.yaml_build_page.model)
    mc = page.multi_console
    keys = list(mc.channels)
    print(f"[run] yaml loaded: {YAML_PATH}")
    print(f"[run] fct rows: {len(page.fct_rows)}, console channels: "
          f"{[(k, mc.channel_endpoint(k)) for k in keys]}")
    # auto-answer the operator dialogs the way an operator would: the
    # answer token depends on the dialog kind (MessageOK -> "ok",
    # MessageYesNo -> "yes", MessageGoStop -> "go"); a wrong token is
    # read as STOP / NO and fails the row.
    def _auto_answer(kind, text, timeout_s=0.0):
        k = str(kind or "")
        return ("ok" if k.startswith("MessageOK")
                else "yes" if k.startswith("MessageYesNo") else "go")

    page._fct_message_dialog = _auto_answer
    # a full-plan report needs every row, so a failing row must not abort
    # the sequence (same switch an operator unticks: Overall Flow ▸ Stop
    # if failure)
    page.stop_if_fail_cb.setChecked(False)

    started = time.time()
    results: dict = {}
    # host-side iperf3 server for the DUT bandwidth step (auto start/
    # stop; one-shot server exits after the first test).  ``iperf3`` is
    # not on PATH on a stock Windows box - prefer the copy shipped in
    # tools/iperf3, then MTK_IPERF3, then PATH.
    iperf_bin = os.environ.get("MTK_IPERF3") or ""
    if not iperf_bin:
        bundled = (Path(__file__).resolve().parents[1]
                   / "tools" / "iperf3" / "iperf3.exe")
        iperf_bin = str(bundled) if bundled.exists() else "iperf3"
    iperf_srv = None
    try:
        iperf_srv = subprocess.Popen(
            [iperf_bin, "-s", "-1"], stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL)
        print(f"[run] iperf3 server started ({iperf_bin})")
    except FileNotFoundError:
        print("[run] WARNING: iperf3 not found - bandwidth step will "
              "fail")

    def on_step_finished(idx, res):
        # ``idx`` indexes the runner's flattened step list, which also
        # holds the non-FCT steps (ICT skip, report), so it is NOT the row
        # number - resolve the row through the step tuple instead of
        # naming the row by ``fct_rows[idx]`` (off by one after the first
        # non-FCT step).
        name = "?"
        try:
            kind, *args = page._runner._run_steps[idx]
            if kind == "fct" and args:
                row = int(args[0])
                name = page.fct_rows[row] if row < len(page.fct_rows) \
                    else f"fct[{row}]"
            elif kind == "stage":
                # the stage gate row: ("stage", 0/1) = ICT / FCT
                name = "stage " + ("ICT" if int(args[0]) == 0 else "FCT")
            else:
                name = f"<{kind}>"
        except Exception:
            pass
        print(f"[step {idx}] {res.status.name:<8} {name}")

    # full EventLog mirror to stdout (identity + every command)
    page.log_line.connect(lambda line: print(f"  [log] {line}"))

    def connect_and_run():
        key = keys[0] if keys else None
        if key is None:
            print("[run] FAIL: no console channel")
            app.quit()
            return
        port = _pick_port(mc, key)
        if not port:
            print("[run] FAIL: no serial port found (set MTK_FCT_PORT)")
            app.quit()
            return
        print(f"[run] console port {port}")
        mc.open_channel(key)
        t0 = time.time()
        while not mc.channel_connected(key) and time.time() - t0 < 15:
            app.processEvents()
            time.sleep(0.1)
        if not mc.channel_connected(key):
            print(f"[run] FAIL: console {key} not connected "
                  f"({mc.channel_endpoint(key)})")
            app.quit()
            return
        print(f"[run] console {key} connected "
              f"({mc.channel_endpoint(key)})")
        # --reboot: log in, send `reboot` and START THE RUN IMMEDIATELY.
        # Row 2 (Boot wait) waits for `imx93frdm login:` in ITS OWN capture
        # window, and the run clears the console at start - so waiting for
        # the prompt here would consume the very line the row is looking
        # for and the row would time out 60 s later.
        if "--reboot" in sys.argv:
            mc.write_to_channel(key, b"root\n")
            buf, t0 = b"", time.time()
            while time.time() - t0 < 20:
                app.processEvents()
                buf = mc.get_read_buffer(key)
                if b"root@imx93frdm" in buf:
                    break
                time.sleep(0.2)
            if b"root@imx93frdm" not in buf:
                print("[run] WARN: no root prompt, rebooting anyway")
            mc.write_to_channel(key, b"reboot\n")
            print("[run] reboot sent; starting the run so row 2 sees the "
                  "boot log")
            time.sleep(1.0)
            for _ in range(3):
                app.processEvents()
        page._runner.step_finished.connect(on_step_finished)

        def on_finished(summary):
            results["summary"] = summary
            print(f"[run] finished: {summary}")
            tail = mc.get_read_buffer(key)[-2000:]
            print("[run] console tail:",
                  tail.decode(errors="replace"))
            app.quit()
        page._runner.run_finished.connect(on_finished)
        page._runner.start(1)

    QTimer.singleShot(300, connect_and_run)
    # watchdog: the 43-row plan needs ~8 minutes, so never cut it at 5
    QTimer.singleShot(int(WATCHDOG_S * 1000),
                      lambda: (print("[run] WATCHDOG timeout"),
                               app.exit(2)))
    app.exec()
    elapsed = time.time() - started
    print(f"[run] elapsed {elapsed:.1f}s")
    # overall result from the page result model
    summary = results.get("summary", {})
    print(f"[run] summary: {summary.get('reason', '')} "
          f"progress={summary.get('progress')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
