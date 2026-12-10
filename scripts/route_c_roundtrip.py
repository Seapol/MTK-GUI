#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Route C round trip: a built plan -> MTK ICT sheet -> design input -> plan.

The point of Route C is the file format, not the netlist: an engineer takes
the plan the tool already produced, exports the MTK ICT Excel sheet, feeds
that sheet back in as the design input, and rebuilds.  The second plan must
carry the same nets, test points and limits as the first one.

Usage:
    python scripts/route_c_roundtrip.py --core 96317 --part FRDM-IMXRT700
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

_spec = importlib.util.spec_from_file_location(
    "walkthrough_build", ROOT / "scripts" / "walkthrough_build.py")
wb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wb)  # type: ignore[union-attr]


def route_c_testable(sheet: Path) -> tuple[dict, dict]:
    from mtkgui.ict.netparse.route_c import parse_mtk_sheet

    result = parse_mtk_sheet(str(sheet))
    testable: dict = {}
    for row in result.power:
        members = [p.strip() for p in str(row.test_point or "").split(",")
                   if p.strip()]
        info = {"category": "Power", "members": members,
                "nominal_v": float(row.nominal_v)}
        testable[row.name] = info
    for row in result.clock:
        members = [p.strip() for p in str(row.test_point or "").split(",")
                   if p.strip()]
        testable[row.name] = {"category": "Clock", "members": members,
                              "nominal_khz": float(row.nominal_khz)}
    for row in result.gnd:
        members = [p.strip() for p in str(row.test_points or "").split(",")
                   if p.strip()]
        testable[row.name] = {"category": "GND", "members": members}
    meta = {"route": "c", "sheet": sheet.name,
            "summary": result.summary(),
            "gate_ok": result.gate_ok, "gate_error": result.gate_error,
            "warnings": list(result.warnings),
            "skipped": [list(item) for item in result.skipped]}
    return testable, meta


def cases(config: dict) -> dict:
    rows = (config.get("test_workflow") or {}).get("ict_test_cases") or []
    out = {}
    for row in rows:
        name = str(row.get("name") or "")
        out[name] = {"kind": row.get("kind"), "low": row.get("low_limit"),
                     "high": row.get("high_limit"),
                     "unit": row.get("unit"),
                     "value": row.get("value")}
    return out


def compare(a: dict, c: dict) -> dict:
    only_a = sorted(set(a) - set(c))
    only_c = sorted(set(c) - set(a))
    diff = []
    for name in sorted(set(a) & set(c)):
        left, right = a[name], c[name]
        fields = [key for key in ("kind", "low", "high", "unit")
                  if left.get(key) != right.get(key)]
        if fields:
            diff.append({"case": name,
                         "fields": {key: [left.get(key), right.get(key)]
                                    for key in fields}})
    return {"count_a": len(a), "count_c": len(c),
            "only_in_a": only_a, "only_in_c": only_c,
            "field_mismatch": diff,
            "identical": not (only_a or only_c or diff)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--core", required=True)
    parser.add_argument("--part", required=True)
    parser.add_argument("--hw", default="A")
    parser.add_argument("--sw", default="A")
    parser.add_argument("--batch", default="EVT (Proto-1)")
    parser.add_argument("--plan-version", default="1.0.0")
    parser.add_argument("--psu-voltage", type=float, default=12.0)
    parser.add_argument("--psu-current", type=float, default=3.0)
    parser.add_argument("--no-rails", dest="rails", action="store_false")
    parser.add_argument("--src", default="")
    parser.add_argument("--no-run", action="store_true")
    args = parser.parse_args()

    from mtkgui import project_config
    from mtkgui.gui.yamlbuild.mtk_sheet_writer import export_mtk_sheet

    folder = wb.project_dir(args.core)
    src = Path(args.src) if args.src else (
        folder / f"{args.part}_{args.core}_A_rev-{args.plan_version}.yaml")
    if not src.exists():
        raise SystemExit(f"no source plan: {src}")

    window = wb.make_window()
    config_a = project_config.load_config(str(src))
    project_config.apply_config(config_a, window.workflow_page,
                                window.equipment_page,
                                window.yaml_build_page.model)

    sheet = folder / f"MTK_ICT_{args.core}_revC.xlsx"
    written = export_mtk_sheet(window.yaml_build_page.model, str(sheet))
    print(f"[export] {sheet.name}: {written} data rows")

    testable, meta = route_c_testable(sheet)
    print(f"[import] {meta['summary']}")
    print(f"[gate] ok={meta['gate_ok']} {meta['gate_error']}")
    for warning in meta["warnings"][:6]:
        print("   warn:", warning)
    if not meta["gate_ok"]:
        print("[stop] the sheet does not pass the Route C gate")
        return 1

    build_args = SimpleNamespace(
        core=args.core, route="b", part=args.part, hw=args.hw, sw=args.sw,
        batch=args.batch, plan_version=args.plan_version, rails=args.rails,
        psu_voltage=args.psu_voltage, psu_current=args.psu_current)
    model, alloc = wb.build_model(build_args, testable, meta)
    errors = model.validate_all()
    if errors:
        print("[FAIL] model invalid:")
        for error in errors[:10]:
            print("   -", error)
        return 1

    window = wb.make_window()
    rows = wb.apply_to_window(window, model, build_args, testable)
    print(f"[seq] {rows} ICT rows, {len(wb.rail_nets(alloc.to_dict()))} rails")

    config_c = project_config.build_config(
        window.workflow_page, window.equipment_page,
        window.yaml_build_page.model.to_dict())
    out = folder / f"{args.part}_{args.core}_C_rev-{args.plan_version}.yaml"
    wb.fix_config(config_c, alloc.to_dict())
    project_config.save_config(config_c, out)
    print(f"[ok] wrote {out} "
          f"({len(config_c.get('test_workflow', {}).get('ict_test_cases', []))}"
          " cases)")

    report = compare(cases(config_a), cases(config_c))
    report_path = out.with_suffix(".roundtrip.json")
    report_path.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"[diff] A={report['count_a']} C={report['count_c']} "
          f"only_in_a={len(report['only_in_a'])} "
          f"only_in_c={len(report['only_in_c'])} "
          f"field_mismatch={len(report['field_mismatch'])}")
    for name in report["only_in_a"][:8]:
        print("   A only:", name)
    for name in report["only_in_c"][:8]:
        print("   C only:", name)
    for item in report["field_mismatch"][:8]:
        print("   diff:", item["case"], item["fields"])
    print(f"[diff] wrote {report_path}")

    if not args.no_run:
        window.equipment_page.configs["measure_channels"] = (
            window._measure_channels)
        verdict, failures, elapsed, timings = wb.run_demo(window)
        window.equipment_page.configs.pop("measure_channels", None)
        print(f"[run] verdict={verdict} in {elapsed:.1f}s "
              f"({len(failures)} non-PASS rows)")
        for line in failures[:20]:
            print("   ", line)
        timing = out.with_suffix(".timing.json")
        timing.write_text(json.dumps(
            [{"kind": k, "row": r, "label": lbl, "status": st,
              "duration_s": (None if d is None else round(float(d), 4))}
             for k, r, lbl, st, d in timings], indent=1), encoding="utf-8")
        print(f"[timing] wrote {timing}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
