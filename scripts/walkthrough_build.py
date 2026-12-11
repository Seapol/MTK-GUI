#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Walkthrough builder: one ICT plan per (project, route) from real inputs.

This script drives the SAME library calls the Yaml Build wizard drives:
the block-02 net parser (Route A netlist / Route B traditional sheet),
the Channel Allocation pool filler, the block-05 sequence generator and
the project config writer.  It exists because the wizard's in-place table
editors cannot be driven by an accessibility automator without crashing
Qt, while the YAML it produces is identical.

Routes:
    a  SPF + NET + BoM   -> parse_nets_file + collapse_route_a
    b  traditional sheet -> parse_results_sheet + collapse_route_b

Usage:
    python scripts/walkthrough_build.py --core 96317 --route a \
        --part FRDM-IMXRT700 --hw A --sw A
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from mtkgui.gui.yamlbuild.channel_allocation import (  # noqa: E402
    CLOCK_BANDS,
    CLOCK_CHANNELS,
    CLOCK_COUNTER_MAX_HZ,
    CLOCK_NO_INSTRUMENT,
    DAQM908A_SENSE_CHANNELS,
    UNSET,
    U2355A_AI_CHANNELS,
    ChannelAllocationData,
    rows_from_testable,
)

MAX_AI_RAILS = 12
CLOCK_TOL_PPM = 50.0


# --------------------------------------------------------------------------
# inputs
# --------------------------------------------------------------------------
def project_dir(core: str) -> Path:
    return ROOT / "projects" / core


def pick(folder: Path, patterns: list[str]) -> Path | None:
    for pattern in patterns:
        hits = sorted(folder.glob(pattern))
        hits = [h for h in hits if not h.name.startswith("~$")]
        if hits:
            return hits[0]
    return None


def num(text) -> float | None:
    """First number in a string ('3.300 V' -> 3.3, '3072.000 kHz' -> 3072)."""
    match = re.search(r"-?\d+(?:\.\d+)?", str(text or ""))
    return float(match.group(0)) if match else None


def best_point(members) -> str:
    members = [m for m in (members or []) if m]
    if not members:
        return UNSET
    for member in members:
        if str(member).upper().startswith(("TP", "CP")):
            return member
    return members[0]


def testable_route_a(core: str) -> tuple[dict, dict, dict]:
    from mtkgui.gui.yamlbuild.parse_nets_v2 import collapse_route_a
    from mtkgui.ict.netparse.parser import parse_nets_file

    folder = project_dir(core)
    net = pick(folder, ["NET-*.net", "*.net"])
    if net is None:
        raise SystemExit(f"no NET file under {folder}")
    state = collapse_route_a(parse_nets_file(str(net)))

    testable: dict = {}
    for row in state.rows:
        if row.category == "Power":
            info = {"category": "Power", "members": list(row.members)}
            volts = num(row.nominal)
            if volts is not None:
                info["nominal_v"] = volts
            testable[row.name] = info
        elif row.category == "SE Clock":
            info = {"category": "Clock", "members": list(row.members)}
            khz = num(row.nominal)
            if khz is not None:
                info["nominal_khz"] = khz
            testable[row.name] = info
    meta = {"route": "a", "net": net.name, "state": state}
    return testable, meta, {"power": len([1 for r in state.rows if r.category == "Power"]),
                            "clock": len([1 for r in state.rows if r.category == "SE Clock"]),
                            "gnd": len([1 for r in state.rows if r.category == "GND"]),
                            "other": len([1 for r in state.rows if r.category == "Other"])}


def testable_route_b(core: str) -> tuple[dict, dict, dict]:
    from mtkgui.gui.yamlbuild.parse_nets_v2 import collapse_route_b
    from mtkgui.ict.netparse.route_b import parse_results_sheet

    folder = project_dir(core)
    sheet = pick(folder, ["*SPREADSHEET*.xlsx", "*ICT*.xlsx"])
    if sheet is None:
        raise SystemExit(f"no traditional ICT workbook under {folder}")
    state = collapse_route_b(parse_results_sheet(str(sheet)))

    testable: dict = {}
    limits: dict = {}
    for row in state.rows:
        if row.category == "Power":
            info = {"category": "Power", "members": list(row.members)}
            volts = num(row.nominal)
            if volts is not None:
                info["nominal_v"] = volts
            testable[row.name] = info
        elif row.category in ("SE Clock", "Clock"):
            info = {"category": "Clock", "members": list(row.members)}
            khz = num(row.nominal)
            if khz is not None:
                info["nominal_khz"] = khz
            testable[row.name] = info
    meta = {"route": "b", "sheet": sheet.name, "state": state,
            "gate_ok": state.gate_ok, "gate_error": state.gate_error}
    return testable, meta, {"power": len([1 for r in state.rows if r.category == "Power"]),
                            "clock": len([1 for r in state.rows if r.category in ("SE Clock", "Clock")]),
                            "other": len([1 for r in state.rows if r.category == "Other"]),
                            "skipped": len(state.skipped or [])}


# --------------------------------------------------------------------------
# allocation
# --------------------------------------------------------------------------
def allocate(testable: dict, rails_enabled: bool = True) -> ChannelAllocationData:
    alloc = ChannelAllocationData()
    sense = iter(DAQM908A_SENSE_CHANNELS)
    rails = iter(U2355A_AI_CHANNELS)
    power_rows = rows_from_testable(testable, "power")
    for row in power_rows:
        row.test_point = best_point(testable.get(row.net, {}).get("members"))
        try:
            channel = next(sense)
            row.impedance = channel
            row.voltage = channel
            if rails_enabled:
                row.power_rails = next(rails)
        except StopIteration:
            pass
    alloc.power = power_rows

    clocks = rows_from_testable(testable, "clock")
    # M213: allocate by instrument capability, never round-robin.  A
    # clock above the fastest counter keeps its Clock row, takes no
    # resource and never reaches the ICT sequence.
    free = list(CLOCK_CHANNELS)
    for row in clocks:
        row.test_point = best_point(testable.get(row.net, {}).get("members"))
        khz = num(row.nominal_khz) or 0.0
        if (testable.get(row.net, {}).get("no_instrument")
                or khz * 1000.0 > CLOCK_COUNTER_MAX_HZ):
            row.se_clock_hz = CLOCK_NO_INSTRUMENT
            row.band = CLOCK_BANDS.get(CLOCK_NO_INSTRUMENT, UNSET)
            continue
        if not khz:
            # M213: an unknown nominal cannot be proven to fit any
            # channel - leave it unallocated (never default the totalizer
            # for a clock that may run at 125 MHz)
            continue
        if khz * 1000.0 > 100e3:
            picks = [c for c in ("U2355A CTR0", "U2355A CTR1") if c in free]
        else:
            picks = [c for c in ("DAQM907A TOT",) if c in free]
        if picks:
            free.remove(picks[0])
            row.se_clock_hz = picks[0]
            row.band = CLOCK_BANDS.get(picks[0], UNSET)
    alloc.clock = clocks
    return alloc


def rail_nets(alloc: dict) -> list[str]:
    derived = []
    for row in (alloc or {}).get("power") or []:
        channel = str(row.get("power_rails") or "")
        net = str(row.get("net") or "").strip()
        if not net or "U2355A AI" not in channel:
            continue
        digits = "".join(c for c in channel if c.isdigit())
        derived.append((int(digits) if digits else 999, net))
    derived.sort(key=lambda item: item[0])
    return [net for _ch, net in derived]


def clock_nets(alloc: dict) -> list[str]:
    return [str(row.get("net") or "").strip()
            for row in (alloc or {}).get("clock") or []
            if str(row.get("se_clock_hz") or "").strip()
            not in ("", UNSET, CLOCK_NO_INSTRUMENT)]


# --------------------------------------------------------------------------
# model
# --------------------------------------------------------------------------
def build_model(args, testable: dict, meta: dict):
    from mtkgui.gui.yamlbuild.model import YamlBuildModel

    model = YamlBuildModel()
    model.enable_all()
    model.set_plan_version(args.plan_version)
    folder = project_dir(args.core)
    spf = pick(folder, ["SPF*.pdf", "*.pdf"])
    bom = pick(folder, ["BOM*.xlsx", "BoM*.xlsx", "*BOM*.xlsx"])

    model.set_params("design_input", {
        "part_number": args.part,
        "product_id": args.core,
        "sw_version": args.sw,
        "hw_version": args.hw,
        "batch": args.batch,
        "ict_block_enabled": True,
        "ict_route": "files" if args.route == "a" else "excel",
        "ict_excel_file": "" if args.route == "a" else str(meta.get("sheet", "")),
        "fct_block_enabled": False,
        "spf_file": f"projects/{args.core}/{spf.name}" if spf else "",
        "net_file": f"projects/{args.core}/{meta.get('net', '')}",
        "bom_file": f"projects/{args.core}/{bom.name}" if bom else "",
    })
    model.set_params("parse_ict", {"netlist_file": meta.get("net", "")})
    model.set_params("instruments", {
        "psu_visa": "TCPIP0::192.168.1.20::inst0",
        "daq_visa": "GPIB0::9::INSTR",
        "dmm_visa": "",
        "channel_alloc": "",
        "self_test": "true",
    })
    model.imported["net"] = {"file": meta.get("net", ""), "raw": ""}
    model.imported["testable_nets"] = testable
    alloc = allocate(testable, rails_enabled=args.rails)
    model.set_channel_allocation(alloc.to_dict())

    rails = rail_nets(alloc.to_dict())
    clocks = clock_nets(alloc.to_dict())
    model.set_params("rails", {
        "sequence": "\n".join(f"{net}:{0.1 * i:.1f}"
                              for i, net in enumerate(rails)),
        "sample_rate_hz": "200", "pre_trigger_s": "-0.5",
        "post_trigger_s": "6.0",
    })
    model.set_params("clocks", {
        "clocks": "\n".join(f"{net}:{int(num(testable[net].get('nominal_khz')) or 32768)}:2"
                            for net in clocks) or "CLK1:32768:2",
    })
    model.set_params("gpios", {"groups": ""})
    model.set_enabled("fct_build", False)
    return model, alloc


def build_sequence(model, testable: dict):
    from mtkgui.gui.yamlbuild.ict_sequence import (
        auto_fill_limits,
        generate_sequence,
    )
    rows = generate_sequence(model.allocated_testable(), model.channel_allocation)
    rows = auto_fill_limits(rows, model.imported.get("testable_nets") or {})
    return rows


def make_window():
    from PySide6.QtWidgets import QApplication
    from mtkgui.main_window import MainWindow
    from mtkgui.permissions import ROLE_SUPERVISOR
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("walkthrough_build")
    return MainWindow(role=ROLE_SUPERVISOR, mode="Virtual")


def apply_to_window(window, model, args, testable):
    from mtkgui.gui.yamlbuild.ict_sequence import (
        daq_ai_rail_count,
        standard_ict_sequence,
    )

    page = window.workflow_page
    window.yaml_build_page.model.apply_state(model.to_dict())
    page.core_edit.setText(args.core)
    page.part_edit.setText(args.part)
    page.batch_edit.setText(args.batch)
    window._on_yaml_apply_committed = lambda: None

    psu = window.equipment_page.configs.setdefault(
        "psu", {"title": "N5747A DC Power Supply"})
    psu.setdefault("params", {}).update({
        "Voltage set (V)": args.psu_voltage,
        "Current limit (A)": args.psu_current,
    })

    window._sync_rails_to_workflow()
    tests = build_sequence(model, testable)
    window._fill_ict_sequence(standard_ict_sequence(
        tests, daq_ai_rail_count(model.channel_allocation)))
    # ---- row kind + measurement-channel map BEFORE the table is filled:
    # the engine resolves every numeric row through
    # equipment.measure_channels[step name]; the wizard writes it when the
    # sequence dialog is applied, a headless build must do it here.
    power = {row.get("net"): row for row in (model.channel_allocation.get("power") or [])}
    clock = {row.get("net"): row for row in (model.channel_allocation.get("clock") or [])}
    steps = []
    channels = {}
    for step in page.ict_steps:
        kind, name = step[0], step[1]
        if kind == "test":
            for prefix, real in (("R-GND - ", "R-GND"),
                                 ("Power Voltage - ", "Power Voltage"),
                                 ("Clock Hz - ", "Clock Hz")):
                if name.startswith(prefix):
                    net = name[len(prefix):].split(" (")[0]
                    kind = real
                    if real == "Clock Hz":
                        entry = clock.get(net) or {}
                        point = str(entry.get("test_point") or "")
                        if point and "(" not in name:
                            name = f"{name} ({point})"
                        channel = str(entry.get("se_clock_hz") or "")
                        try:
                            khz = float(str(entry.get("nominal_khz") or 0))
                        except ValueError:
                            khz = 0.0
                        if khz > 100 and channel == "DAQM907A TOT":
                            channel = "U2355A CTR0"
                    elif real == "R-GND":
                        channel = str((power.get(net) or {}).get("impedance") or "")
                    else:
                        channel = str((power.get(net) or {}).get("voltage") or "")
                    if channel:
                        channels[name] = channel
                    break
        steps.append((kind, name) + tuple(step[2:]))
    page.ict_steps = steps
    window._measure_channels = channels
    page.load_fct_cases([])
    page._overall_en[0] = True          # ICT stage on
    page._overall_en[1] = False         # ICT-only plan: FCT stage off
    window.yaml_build_page.refresh_all()
    return len(page.ict_steps)


def run_demo(window) -> tuple[str, list[str], float, list[tuple]]:
    page = window.workflow_page
    runner = page._runner
    timings: list[tuple] = []
    original = runner._put

    def spy(kind, row, status, measured=None, duration=None):
        timings.append((kind, row, page.ict_steps[row][1] if kind == "ict"
                        and row < len(page.ict_steps) else str(row),
                        str(status), duration))
        return original(kind, row, status, measured, duration)

    runner._put = spy
    started = time.perf_counter()
    try:
        page.run_demo()
    finally:
        runner._put = original
    elapsed = time.perf_counter() - started
    verdict = runner.verdict() or "—"
    failures = []
    for kind, rows, steps in (("ict", page.ict_enables, page.ict_steps),):
        for index, enabled in enumerate(rows):
            if not enabled:
                continue
            text = runner._results.get((kind, index), "")
            if text in ("FAIL", "Error", "TBD"):
                failures.append(f"{kind}#{index} {text}: {steps[index][1]}")
    return verdict, failures, elapsed, timings


KIND_PREFIX = {"R-GND - ": "R-GND",
               "Power Voltage - ": "Power Voltage",
               "Clock Hz - ": "Clock Hz"}


def fix_config(config: dict, alloc) -> None:
    """Row kind + measurement channel map (the wizard writes both when the
    sequence dialog applies; a headless build must do it explicitly)."""
    rows = config.get("test_workflow", {}).get("ict_test_cases") or []
    power = {row.get("net"): row for row in (alloc.get("power") or [])}
    clock = {row.get("net"): row for row in (alloc.get("clock") or [])}
    channel_map: dict = {}
    for row in rows:
        name = str(row.get("name") or "")
        for prefix, kind in KIND_PREFIX.items():
            if name.startswith(prefix):
                net = name[len(prefix):].split(" (")[0]
                row["kind"] = kind
                if kind == "Clock Hz":
                    point = str((clock.get(net) or {}).get("test_point") or "")
                    if point and "(" not in name:
                        row["name"] = f"{name} ({point})"
                    entry = clock.get(net) or {}
                    channel = str(entry.get("se_clock_hz") or "")
                    khz = num(entry.get("nominal_khz")) or 0.0
                    # auto-assign runs before the nominal is typed in a
                    # headless build: re-pick by band so a >100 kHz clock
                    # never lands on the 907A totalizer
                    if channel == CLOCK_NO_INSTRUMENT:
                        channel = ""          # no channel: not measured
                    elif khz > CLOCK_COUNTER_MAX_HZ / 1000.0:
                        channel = ""          # above the rack
                    elif khz > 100 and channel == "DAQM907A TOT":
                        channel = "U2355A CTR0"
                        entry["se_clock_hz"] = channel
                    if channel:
                        channel_map[row["name"]] = channel
                elif kind == "R-GND":
                    channel_map[name] = (power.get(net) or {}).get("impedance") or ""
                else:
                    channel_map[name] = (power.get(net) or {}).get("voltage") or ""
                break
    equipment = config.setdefault("equipment", {})
    equipment["measure_channels"] = {k: v for k, v in channel_map.items() if v}
    rails = [row.get("power_rails") for row in (alloc.get("power") or [])
             if row.get("power_rails")]
    equipment["rail_channels"] = [r.split()[-1] for r in rails]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--core", required=True)
    parser.add_argument("--route", choices=["a", "b"], default="a")
    parser.add_argument("--part", required=True)
    parser.add_argument("--hw", default="A")
    parser.add_argument("--sw", default="A")
    parser.add_argument("--batch", default="EVT (Proto-1)")
    parser.add_argument("--plan-version", default="1.0.0")
    parser.add_argument("--psu-voltage", type=float, default=12.0)
    parser.add_argument("--psu-current", type=float, default=3.0)
    parser.add_argument("--no-rails", dest="rails", action="store_false")
    parser.add_argument("--clock-nominal", action="append", default=[],
                        help="NET=KHZ - engineer-confirmed clock frequency")
    parser.add_argument("--drop-net", action="append", default=[],
                        help="NET - engineer ruling: not testable, belongs to Other")
    parser.add_argument("--clock-no-instrument", action="append", default=[],
                        help="NET - engineer ruling: clock above the rack, "
                             "keep as Clock, assign no resource")
    parser.add_argument("--no-run", action="store_true")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    if args.route == "a":
        testable, meta, counts = testable_route_a(args.core)
    else:
        testable, meta, counts = testable_route_b(args.core)
    print(f"[parse] route {args.route}: {json.dumps(counts)}")

    for item in args.clock_nominal:
        net, _, khz = item.partition("=")
        if net in testable:
            testable[net]["nominal_khz"] = float(khz)
            print(f"[clock] {net} = {khz} kHz (engineer input)")

    for net in args.drop_net:
        dropped = testable.pop(net, None)
        if dropped is not None:
            print(f"[drop] {net} -> Other (engineer ruling, not tested)")

    for net in args.clock_no_instrument:
        if net in testable:
            testable[net]["no_instrument"] = True
            print(f"[clock] {net}: above the rack - no resource, not tested")

    model, alloc = build_model(args, testable, meta)
    errors = model.validate_all()
    if errors:
        print("[FAIL] model invalid:")
        for error in errors[:10]:
            print("   -", error)
        return 1

    window = make_window()
    rows = apply_to_window(window, model, args, testable)
    print(f"[seq] {rows} ICT rows, {len(rail_nets(alloc.to_dict()))} DAQ AI rails")

    from mtkgui import project_config
    config = project_config.build_config(
        window.workflow_page, window.equipment_page,
        window.yaml_build_page.model.to_dict())
    out = Path(args.out) if args.out else (
        project_dir(args.core) /
        f"{args.part}_{args.core}_{args.route.upper()}_rev-{args.plan_version}.yaml")
    fix_config(config, alloc.to_dict())
    project_config.save_config(config, out)
    print(f"[ok] wrote {out} "
          f"({len(config.get('test_workflow', {}).get('ict_test_cases', []))} cases)")

    if not args.no_run:
        # the demo rack reads the live Equipment dict; the map is injected
        # only for the run (a persistent key would break _equipment_to_yaml)
        window.equipment_page.configs["measure_channels"] = window._measure_channels
        verdict, failures, elapsed, timings = run_demo(window)
        window.equipment_page.configs.pop("measure_channels", None)
        print(f"[run] verdict={verdict} in {elapsed:.1f}s "
              f"({len(failures)} non-PASS rows)")
        for line in failures[:20]:
            print("   ", line)
        slow = sorted([t for t in timings if t[4]], key=lambda t: -float(t[4]))
        print("[timing] slowest steps:")
        for kind, row, label, status, duration in slow[:8]:
            print(f"    {float(duration):6.2f}s  {status:7} {label[:48]}")
        report = out.with_suffix(".timing.json")
        report.write_text(json.dumps(
            [{"kind": k, "row": r, "label": lbl, "status": st,
              "duration_s": (None if d is None else round(float(d), 4))}
             for k, r, lbl, st, d in timings], indent=1), encoding="utf-8")
        print(f"[timing] wrote {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
