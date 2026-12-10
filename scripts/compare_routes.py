#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compare the Route A and Route B plans of one project, case by case.

The output is evidence for the engineer's A/B review: which nets each route
found, where the nominal / limits / test point differ, and which route is
silent about something the other one tests.  It never decides a winner.

Usage:
    python scripts/compare_routes.py --core 97122 \
        --a projects/97122/X-RING-OPTIC-ETH_97122_A_rev-1.0.0.yaml \
        --b projects/97122/X-RING-OPTIC-ETH_97122_B_rev-1.0.0.yaml
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mtkgui import project_config  # noqa: E402

KIND_ORDER = ("R-GND", "Power Voltage", "Clock Hz")


def cases(path: Path) -> dict:
    config = project_config.load_config(str(path))
    rows = (config.get("test_workflow") or {}).get("ict_test_cases") or []
    out = {}
    for row in rows:
        name = str(row.get("name") or "")
        net = name
        for prefix in ("R-GND - ", "Power Voltage - ", "Clock Hz - "):
            if name.startswith(prefix):
                net = name[len(prefix):].split(" (")[0]
                break
        kind = str(row.get("kind") or "")
        out[f"{kind}|{net}"] = {"net": net, "case": name, "kind": kind,
                    "value": row.get("value"),
                    "low": row.get("low_limit"),
                    "high": row.get("high_limit"),
                    "unit": row.get("unit")}
    return out


def _limits(row: dict) -> tuple:
    return (row.get("low"), row.get("high"))


def compare(a: dict, b: dict) -> dict:
    only_a = sorted(set(a) - set(b))
    only_b = sorted(set(b) - set(a))
    shared = sorted(set(a) & set(b))
    nominal_diff, limit_diff, kind_diff = [], [], []
    for key in shared:
        left, right = a[key], b[key]
        net = left.get("net") or key
        lv, rv = left.get("value"), right.get("value")
        if str(lv) != str(rv):
            nominal_diff.append({"net": net, "a": lv, "b": rv})
        if _limits(left) != _limits(right):
            limit_diff.append({"net": net,
                               "a": {"low": left.get("low"),
                                     "high": left.get("high")},
                               "b": {"low": right.get("low"),
                                     "high": right.get("high")}})
        if left.get("kind") != right.get("kind"):
            kind_diff.append({"net": net, "a": left.get("kind"),
                              "b": right.get("kind")})
    by_kind = {}
    for label, rows in (("a", a), ("b", b)):
        counts = {}
        for row in rows.values():
            counts[row.get("kind")] = counts.get(row.get("kind"), 0) + 1
        by_kind[label] = counts
    return {
        "counts": {"a": len(a), "b": len(b), "shared": len(shared)},
        "by_kind": by_kind,
        "only_in_a": only_a,
        "only_in_b": only_b,
        "nominal_diff": nominal_diff,
        "limit_diff": limit_diff,
        "kind_diff": kind_diff,
    }


def markdown(report: dict, core: str, a_name: str, b_name: str) -> str:
    counts = report["counts"]
    lines = [f"# {core} Route A vs Route B", "",
             f"- A: `{a_name}` — {counts['a']} cases",
             f"- B: `{b_name}` — {counts['b']} cases",
             f"- shared nets: {counts['shared']}", ""]
    lines.append("## Cases by kind")
    lines.append("")
    lines.append("| kind | A | B |")
    lines.append("|---|---|---|")
    for kind in KIND_ORDER:
        lines.append(f"| {kind} | {report['by_kind']['a'].get(kind, 0)} | "
                     f"{report['by_kind']['b'].get(kind, 0)} |")
    lines.append("")

    def block(title: str, rows: list, fmt) -> None:
        lines.append(f"## {title} ({len(rows)})")
        lines.append("")
        if not rows:
            lines.append("None.")
            lines.append("")
            return
        lines.append("| net | A | B |")
        lines.append("|---|---|---|")
        for row in rows[:60]:
            lines.append(fmt(row))
        if len(rows) > 60:
            lines.append(f"| ... | {len(rows) - 60} more | |")
        lines.append("")

    block("Only in A", report["only_in_a"],
          lambda net: f"| {net} | yes | - |")
    block("Only in B", report["only_in_b"],
          lambda net: f"| {net} | - | yes |")
    block("Nominal differs", report["nominal_diff"],
          lambda row: f"| {row['net']} | {row['a']} | {row['b']} |")
    block("Limits differ", report["limit_diff"],
          lambda row: (f"| {row['net']} | "
                       f"{row['a']['low']} / {row['a']['high']} | "
                       f"{row['b']['low']} / {row['b']['high']} |"))
    block("Kind differs", report["kind_diff"],
          lambda row: f"| {row['net']} | {row['a']} | {row['b']} |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--core", required=True)
    parser.add_argument("--a", required=True)
    parser.add_argument("--b", required=True)
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    a_path, b_path = Path(args.a), Path(args.b)
    report = compare(cases(a_path), cases(b_path))
    out = Path(args.out) if args.out else (
        a_path.parent / f"{args.core}_route_ab_comparison")
    json_path = out.with_suffix(".json")
    md_path = out.with_suffix(".md")
    json_path.write_text(json.dumps(report, indent=1), encoding="utf-8")
    md_path.write_text(markdown(report, args.core, a_path.name, b_path.name),
                       encoding="utf-8")
    counts = report["counts"]
    print(f"[compare] A={counts['a']} B={counts['b']} shared={counts['shared']}")
    print(f"[compare] only_in_a={len(report['only_in_a'])} "
          f"only_in_b={len(report['only_in_b'])} "
          f"nominal_diff={len(report['nominal_diff'])} "
          f"limit_diff={len(report['limit_diff'])} "
          f"kind_diff={len(report['kind_diff'])}")
    print(f"[compare] wrote {md_path}")
    print(f"[compare] wrote {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
