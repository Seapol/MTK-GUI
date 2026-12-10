# -*- coding: utf-8 -*-
"""Build the FRDM-IMX93 FCT-only release plan + runnable project YAML.

Source of truth
---------------
``docs/fct/FRDM-IMX93-FCT-Test-Cases.xlsx`` (sheet "YAML Steps", 41 rows
Y01-Y41).  The workbook states it is "verbatim from rev 1.3.2", and the
rev 1.3.2 project file already carries the same 41 steps with the full
console / RF parameter set.  This script therefore RE-ISSUES that state
through the current Yaml Build model instead of hand-transcribing it,
and proves the equality row by row before writing anything.

What it writes
--------------
1. ``<out>/<part>_<core>_<batch>_HW-A_SW-A_rev-<plan>.yaml``  (release plan,
   produced by the same ``publish.publish`` call node 07 uses).
2. ``<out>/<same stem>_project.yaml`` - the runnable project config
   (test_workflow.fct_test_cases, 41 cases) so the plan can be applied
   and run as soon as the board is on the bench.

Only the FCT block is enabled (ICT block off), so the plan scope is
``fct`` and the wizard route is 01 -> 03 -> 04 -> 06 -> 07.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from datetime import datetime
from pathlib import Path

import openpyxl
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mtkgui import project_config                      # noqa: E402
from mtkgui.gui.yamlbuild import publish as pub        # noqa: E402
from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402
from mtkgui.engine import yaml_validation              # noqa: E402
from mtkgui.gui.yamlbuild.steps_v2 import STEP_KEYS    # noqa: E402

DEFAULT_SRC = ROOT / "examples/fct_frdm_imx93" / \
    "FRDM-IMX93_i.MX93_EVT-(Proto-1)_rev_1.3.2.yaml"
DEFAULT_XLSX = ROOT / "docs/fct/FRDM-IMX93-FCT-Test-Cases.xlsx"


def read_steps_sheet(path: Path) -> list[dict]:
    """Return the 41 YAML Steps rows as dicts."""
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb["YAML Steps"]
    header = [c for c in next(ws.iter_rows(min_row=2, max_row=2,
                                           values_only=True))]
    rows = []
    for raw in ws.iter_rows(min_row=3, values_only=True):
        if not raw or not raw[0]:
            continue
        rows.append({str(h).strip(): v for h, v in zip(header, raw)})
    return rows


def _norm(value) -> str:
    return " ".join(str(value if value is not None else "").split())


def compare_with_cases(rows: list[dict], cases: list[dict]) -> list[str]:
    """Row-by-row proof that the workbook and the YAML agree.

    Checks the fields the workbook actually carries: step name, channel,
    timeout, the pass / fail expectation (as a substring of the step's
    own keyword or send text) and the command / action text.
    """
    problems: list[str] = []
    if len(rows) != len(cases):
        problems.append(f"row count: excel {len(rows)} vs yaml {len(cases)}")
    for index, (row, case) in enumerate(zip(rows, cases), start=1):
        step = ((case.get("op_params") or {}).get("fct_step")) or {}
        params = step.get("params") or {}
        name = _norm(row.get("Step name"))
        if _norm(case.get("name")) != name:
            problems.append(f"#{index} name: {case.get('name')!r} != {name!r}")
        channel = _norm(row.get("Channel"))
        if channel not in ("-", "") and _norm(step.get("channel")) != channel:
            problems.append(f"#{index} {name} channel: "
                            f"{step.get('channel')!r} != {channel!r}")
        timeout = row.get("Timeout (s)") or 0
        try:
            timeout = float(timeout)
        except (TypeError, ValueError):
            timeout = 0.0
        if abs(float(step.get("timeout_s") or 0.0) - timeout) > 1e-6:
            problems.append(f"#{index} {name} timeout: "
                            f"{step.get('timeout_s')} != {timeout}")
        expect_pass = _norm(row.get("Expect pass"))
        step_type = _norm(step.get("type"))
        if expect_pass.startswith("Contains "):
            # keyword rows: the literal must live in the step keywords
            haystack = " ".join([
                _norm(step.get("command")),
                _norm(params.get("expect_pass_re")),
                _norm(params.get("wait_pattern")),
            ])
            core = expect_pass.replace("Contains ", "").strip("'\"")
            if core and core not in haystack:
                problems.append(f"#{index} {name} expect_pass "
                                f"{core!r} not in step keywords")
        elif expect_pass and expect_pass != "-":
            # prose rows: the judgement must live in the step params
            problems.extend(_check_prose(index, name, step_type,
                                         expect_pass, params))
    return problems


def _check_prose(index: int, name: str, step_type: str,
                 expect_pass: str, params: dict) -> list[str]:
    """Verify a prose "Expect pass" against the step's structured params."""
    out: list[str] = []
    rf = params.get("fct_rf") or {}
    if step_type in ("power_on", "power_off"):
        if not _norm(params.get("style")):
            out.append(f"#{index} {name} power step without dialog style")
    elif params.get("setup_only"):
        if "setup only" not in expect_pass.lower():
            out.append(f"#{index} {name} setup_only but excel says "
                       f"{expect_pass!r}")
    elif step_type in ("serial_put", "serial_pull"):
        key = ("fct_serial_push" if step_type == "serial_put"
               else "fct_serial_transfer")
        if not isinstance(params.get(key), dict):
            out.append(f"#{index} {name} {step_type} without {key}")
    elif step_type == "scan" or step_type == "ping":
        rssi = rf.get("rssi_min")
        if rssi is None or int(rssi) != -70:
            out.append(f"#{index} {name} rssi_min {rssi!r} != -70")
        if rf.get("ssid") and rf.get("ssid") not in expect_pass:
            out.append(f"#{index} {name} ssid {rf.get('ssid')!r} "
                       "missing in excel prose")
    elif step_type == "iperf":
        cfg = params.get("fct_wifi_iperf") or {}
        if float(cfg.get("min_mbps") or 0) != 100.0:
            out.append(f"#{index} {name} min_mbps {cfg.get('min_mbps')!r}"
                       " != 100.0")
    elif step_type == "rssi":                       # Bluetooth
        if int(rf.get("rssi_min") or 0) != -70:
            out.append(f"#{index} {name} bt rssi_min "
                       f"{rf.get('rssi_min')!r} != -70")
        if rf.get("expected_name") not in expect_pass:
            out.append(f"#{index} {name} bt name "
                       f"{rf.get('expected_name')!r} missing in excel prose")
    return out


def build_model(src: Path, hw: str, sw: str, plan_version: str) -> dict:
    """Load the legacy state and return the FCT-only model."""
    legacy_state = (project_config.load_config(str(src))
                    .get("yaml_build_state") or {})
    state = copy.deepcopy(legacy_state)
    design = ((state.get("modules") or {})
              .get("design_input") or {}).get("params") or {}
    design["hw_version"] = hw
    design["sw_version"] = sw
    design["ict_block_enabled"] = "false"
    design["fct_block_enabled"] = "true"
    model = YamlBuildModel()
    model.apply_state(state)
    model.set_plan_version(plan_version)
    # FCT-only: every ICT-block module leaves the plan
    for key in ("parse_ict", "instruments", "rails", "clocks", "gpios"):
        model.set_enabled(key, False)
    model.set_enabled("fct_build", True)
    # release needs the reachable route locked: 01 / 03 / 04 / 06
    for key in STEP_KEYS:
        if key in ("design_input", "firmware", "equipment", "build_fct"):
            model.set_locked(key, True)
    return model


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", default=str(DEFAULT_SRC))
    parser.add_argument("--xlsx", default=str(DEFAULT_XLSX))
    parser.add_argument("--hw", default="A")
    parser.add_argument("--sw", default="A")
    parser.add_argument("--plan-version", default="1.3.2")
    parser.add_argument("--out", default=str(ROOT / "projects/FRDM-IMX93/release"))
    args = parser.parse_args()

    src = Path(args.src)
    rows = read_steps_sheet(Path(args.xlsx))
    legacy = project_config.load_config(str(src))
    cases = ((legacy.get("test_workflow") or {})
             .get("fct_test_cases") or [])
    problems = compare_with_cases(rows, cases)
    report = {
        "when": datetime.now().isoformat(timespec="seconds"),
        "xlsx": str(args.xlsx), "src_yaml": str(src),
        "excel_rows": len(rows), "yaml_cases": len(cases),
        "mismatches": problems,
    }
    print(json.dumps({k: v for k, v in report.items()
                      if k != "mismatches"}, indent=2))
    if problems:
        print("MISMATCHES:")
        for line in problems[:40]:
            print("  -", line)
        return 2

    model = build_model(src, args.hw, args.sw, args.plan_version)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    plan_path = pub.publish(model, "release", out_dir)
    print("release plan:", plan_path)

    # runnable project YAML next to the plan
    doc = copy.deepcopy(legacy)
    doc.setdefault("project", {})
    doc["project"]["revision"] = args.plan_version
    doc["project"]["created"] = datetime.now().isoformat(timespec="seconds")
    doc.setdefault("product", {})
    doc["product"]["hw_version"] = args.hw
    state = model.to_dict()
    design = ((state.get("modules") or {})
              .get("design_input") or {}).get("params") or {}
    design["hw_version"] = args.hw
    design["sw_version"] = args.sw
    doc["yaml_build_state"] = state
    project_path = plan_path.with_name(plan_path.stem + "_project.yaml")
    project_config.save_config(doc, str(project_path))
    print("project yaml:", project_path)

    # read back through a different path and validate
    reloaded = project_config.load_config(str(project_path))
    re_cases = ((reloaded.get("test_workflow") or {})
                .get("fct_test_cases") or [])
    issues = yaml_validation.validate_project_yaml(reloaded)
    print(json.dumps({
        "reloaded_cases": len(re_cases),
        "validation_issues": [str(i) for i in issues][:20],
        "plan_scope": pub.plan_scope(model),
        "plan_version": model.plan_version,
    }, indent=2))
    (out_dir / "fct_build_report.json").write_text(
        json.dumps({**report, "plan": str(plan_path),
                    "project": str(project_path),
                    "validation_issues": [str(i) for i in issues]},
                   indent=2), encoding="utf-8")
    return 0 if not issues else 3


if __name__ == "__main__":
    raise SystemExit(main())
