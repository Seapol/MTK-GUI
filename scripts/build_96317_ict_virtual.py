#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the 96317 ICT example YAML through Route A and run it virtually.

ICT-only demo (no FCT), Virtual mode (no physical instruments):

  * the wizard owns the parse - node 01 records the NET / SPF / BOM, node
    02 runs its own Route A parser (no hand-rolled ``parse_testable_nets``);
  * the Channel Allocation pools are filled to capacity (the 96624 rule):
    DAQM908A sense channels (R-GND + voltage) and the 12 U2355A AI rail
    channels for the first power nets, the SE clock channel, the 24 DIO
    channels;
  * node 04 authors the one net the sheet cannot derive: ``DMIC_CLK``
    has no number + unit in its name, so the operator-visible Nominal
    cell gets the IMXRT DMIC MCLK nominal 3072 kHz and the Test Point
    cell gets ``TP_C2`` (the counter routing token) (see
    ``.trae/documents/m9-dio-autoappend-clock-nominal.md``);
  * node 05 (Build ICT) owns the sequence - its prompt rows and the
    clock test point are written to the Test Work Flow page through the
    same ``_ict_step_from_yaml`` converter as "Load current yaml"
    (one ICT sequence source);
  * the YAML is written to
    ``projects/96317/FRDM-IMXRT700_96317_ICT_virtual_v1.yaml``, verified
    through ``project_config.load_config`` and run end to end headless in
    Virtual mode; the per-step table + verdict go to
    ``.trae/documents/m180-96317-ict-virtual.log``.

Usage (from the repository root):
    python scripts/build_96317_ict_virtual.py
"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from mtkgui.gui.yamlbuild.channel_allocation import (  # noqa: E402
    CLOCK_CHANNELS,
    DAQM908A_SENSE_CHANNELS,
    GPIO_DIO_CHANNELS,
    U2355A_AI_CHANNELS,
    UNSET,
    ChannelAllocationData,
    rows_from_testable,
)
from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

CORE = "96317"
PART = "FRDM-IMXRT700"
BATCH = "EVT (Proto-1)"
VERSION = "1"
OUT_DIR = ROOT / "projects" / CORE
OUT_NAME = f"{PART}_{CORE}_ICT_virtual_v{VERSION}.yaml"
LOG_PATH = ROOT / ".trae" / "documents" / "m180-96317-ict-virtual.log"
NET_NAME = "NET-96317_A.net"
SPF_NAME = "SPF-96317_a.pdf"
BOM_NAME = "BOM-750-96317.xlsx"
#: the stored design paths are repo-relative (never this machine's
#: absolute path and never a worktree) so the YAML opens from any checkout
NET_REL = f"projects/{CORE}/{NET_NAME}"
SPF_REL = f"projects/{CORE}/{SPF_NAME}"
BOM_REL = f"projects/{CORE}/{BOM_NAME}"

#: 96317 input rail: DC_5V_IN -> N5747A setpoints
DEMO_PSU_VOLTAGE_V = 5.0
DEMO_PSU_CURRENT_A = 3.0

#: DMIC_CLK carries no "number + unit" in its name: the IMXRT DMIC MCLK
#: nominal (3.072 MHz) is authored like an operator would type it, and
#: the counter routing token (TP_C2 -> U2355A CTR0) has no source in the
#: sheet either - node 04 authors both.
CLOCK_NET = "DMIC_CLK"
CLOCK_KHZ = 3072.0
CLOCK_TP = "TP_C2"
_CLOCK_HZ = CLOCK_KHZ * 1000.0

MAX_GPIO_ROWS = 24          # U2355A DIO pool (Control IO)


def best_test_point(members):
    """TP probe pin when present, else the first pin (auto rule)."""
    members = [m for m in (members or []) if m]
    if not members:
        return UNSET
    probe = next((m for m in members
                  if m.upper().startswith("TP")), None)
    return probe or members[0]


def build_allocation(testable: dict) -> ChannelAllocationData:
    """Fill every resource pool to capacity; excess nets left alone."""
    alloc = ChannelAllocationData()
    sense = iter(DAQM908A_SENSE_CHANNELS)
    rails = iter(U2355A_AI_CHANNELS)
    alloc.power = []
    for row in rows_from_testable(testable, "power"):
        row.test_point = best_test_point(
            testable.get(row.net, {}).get("members"))
        try:
            channel = next(sense)
            row.impedance = channel
            row.voltage = channel
            row.power_rails = next(rails)
        except StopIteration:
            pass
        alloc.power.append(row)

    clocks = rows_from_testable(testable, "clock")
    for row in clocks:
        row.test_point = best_test_point(
            testable.get(row.net, {}).get("members"))
        # the authored 3.072 MHz exceeds the DAQM907A totalizer band
        # (0..100 kHz): the U2355A counter owns it (M99 hard check)
        row.se_clock_hz = "U2355A CTR0" if row.net == CLOCK_NET \
            else CLOCK_CHANNELS[0]
    alloc.clock = clocks

    gpio = rows_from_testable(testable, "gpio")[:MAX_GPIO_ROWS]
    dio = iter(GPIO_DIO_CHANNELS)
    for row in gpio:
        row.test_point = best_test_point(
            testable.get(row.net, {}).get("members"))
        try:
            row.dio_channel = next(dio)
        except StopIteration:
            pass
    alloc.gpio = gpio
    return alloc


def rail_nets(alloc: dict) -> list[str]:
    """The DAQ AI power-rails (ordered by U2355A AI channel number)."""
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


def build_model() -> tuple[YamlBuildModel, YamlBuildWizard]:
    """Node 01 values -> the wizard's own Route A parse -> allocation."""
    model = YamlBuildModel()
    model.enable_all()
    model.set_plan_version(VERSION)
    wizard = YamlBuildWizard(model=model)

    wizard.goto("design_input")
    design = {
        "product_id": CORE, "part_number": PART,
        "sw_version": "1.0.0", "hw_version": "1.0.0",
        "batch": BATCH,
        "ict_route": "files",
        "net_file": NET_REL,
        "spf_file": SPF_REL,
        "bom_file": BOM_REL,
        "fct_block_enabled": "false",
    }
    wizard._panels["design_input"].set_values(design)
    # the panel does not emit on set_values - persist the same values
    model.set_params("design_input", design)
    model.set_params("parse_ict", {"netlist_file": NET_NAME})
    model.set_params("instruments", {
        "psu_visa": "TCPIP0::192.168.1.20::inst0",
        "daq_visa": "GPIB0::9::INSTR",
        "dmm_visa": "",
        "channel_alloc": "",
        "self_test": "true",
    })
    wizard.goto("parse_ict")
    wizard._parse_route_a(wizard._panels["parse_ict"], notify=False)
    summary = wizard._panels["parse_ict"].lbl_summary.text()
    if "Parsed" not in summary and "Power" not in summary:
        raise SystemExit(f"[FAIL] Route A parse failed: {summary}")
    testable = model.imported.get("testable_nets") or {}
    if not testable:
        raise SystemExit("[FAIL] Route A produced no testable nets")

    alloc = build_allocation(testable)
    model.set_channel_allocation(alloc.to_dict())

    # rails / clocks / gpios module params (legacy no-UI mirrors)
    rails = rail_nets(alloc.to_dict())
    model.set_params("rails", {
        "sequence": "\n".join(f"{net}:{0.1 * i:.1f}"
                              for i, net in enumerate(rails)),
        "sample_rate_hz": "200",
        "pre_trigger_s": "-0.5",
        "post_trigger_s": "6.0",
    })
    model.set_params("clocks", {
        "clocks": f"{CLOCK_NET}:{int(_CLOCK_HZ)}:2",
    })
    model.set_params("gpios", {
        "groups": "\n".join(
            f"{row.net}:{row.test_point}:in:none" for row in alloc.gpio),
    })
    # ICT-only plan: the FCT build stays disabled
    model.set_enabled("fct_build", False)

    # node 04: the sheet cannot derive DMIC_CLK - the operator types its
    # Nominal and its Test Point (the counter routing token TP_C2)
    wizard.goto("equipment")
    panel = wizard._panels["equipment"]
    clock_index = next((i for i, row in
                        enumerate(panel._config.clock_rows)
                        if row.net == CLOCK_NET), None)
    if clock_index is None:
        raise SystemExit(f"[FAIL] {CLOCK_NET} missing from node 04")
    panel.clock_table.item(clock_index, 1).setText(CLOCK_TP)
    panel.clock_table.item(clock_index, 2).setText(f"{CLOCK_KHZ:g}")
    row = panel._config.clock_rows[clock_index]
    if not row.nominal_hz or not row.resource:
        raise SystemExit(
            f"[FAIL] {CLOCK_NET} nominal/resource stayed empty: "
            f"{row.nominal_hz} / {row.resource!r}")
    if str(row.tp or "").strip() != CLOCK_TP:
        raise SystemExit(
            f"[FAIL] {CLOCK_NET} test point stayed {row.tp!r}, "
            f"expected {CLOCK_TP}")
    model.set_station_resource(panel.values())
    # node 05: the Build ICT sequence is seeded from node 04 facts; its
    # engine cases (prompt rows + the clock test point) are the one ICT
    # sequence source the workflow page runs
    wizard.goto("build_ict")
    return model, wizard


def make_window():
    from PySide6.QtWidgets import QApplication
    from mtkgui.main_window import MainWindow
    from mtkgui.permissions import ROLE_SUPERVISOR
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("build_96317_ict_virtual")
    return MainWindow(role=ROLE_SUPERVISOR, mode="Virtual")


def apply_to_window(window, model, wizard) -> None:
    """Push the wizard model into the real pages (Load-current-yaml path)."""
    page = window.workflow_page
    window.yaml_build_page.model.apply_state(model.to_dict())
    page.core_edit.setText(CORE)
    page.part_edit.setText(PART)
    page.batch_edit.setText(BATCH)
    window._on_yaml_apply_committed = lambda: None   # no save dialogs

    psu = window.equipment_page.configs.setdefault(
        "psu", {"title": "N5747A DC Power Supply"})
    psu.setdefault("params", {}).update({
        "Voltage set (V)": DEMO_PSU_VOLTAGE_V,
        "Current limit (A)": DEMO_PSU_CURRENT_A})

    # M182: the sequence comes from node 05 (Build ICT), not the legacy
    # builder - write its engine cases into the workflow page through the
    # same converter Load-current-yaml uses (one ICT sequence source).
    from mtkgui.project_config import _ict_step_from_yaml
    build_panel = wizard._panels["build_ict"]
    cases = build_panel.engine_cases(model.get_station_resource())
    window._sync_rails_to_workflow()
    window._fill_ict_sequence([_ict_step_from_yaml(c) for c in cases])
    # ICT-only: no FCT cases + ICT on / Overall Flow FCT stage off
    page.load_fct_cases([])
    page._overall_en[0] = True
    page._overall_en[1] = False
    window.yaml_build_page.refresh_all()


def run_virtual_demo(window, log_lines: list[str]) -> tuple[str, list]:
    """Run the full flow headless in Virtual mode, return verdict + rows."""
    page = window.workflow_page
    runner = page._runner
    page.run_demo()          # page API: hands the PSU setpoints to the rack
    verdict = runner.verdict() or "—"
    log_lines.append("row | name | measured | verdict")
    log_lines.append("----+------+----------+--------")
    rows = []
    for r, (step, enabled) in enumerate(zip(page.ict_steps,
                                            page.ict_enables)):
        kind = str(step[0])
        name = str(step[1])
        if not enabled:
            log_lines.append(f"{r} | {name} | - | disabled")
            continue
        result = runner._results.get(("ict", r), "")
        measured = runner._measured.get(("ict", r), "")
        log_lines.append(f"{r} | {name} | {measured or '—'} | {result}")
        rows.append((r, kind, name, measured, result))
    return verdict, rows


def main() -> int:
    started = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # the wizard is a QWidget - the app must exist before node 01 is built
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("build_96317_ict_virtual")
    model, wizard = build_model()
    errors = model.validate_all()
    if errors:
        print("[FAIL] model invalid:")
        for error in errors[:10]:
            print("   -", error)
        return 1

    window = make_window()
    apply_to_window(window, model, wizard)

    from mtkgui import project_config
    config = project_config.build_config(
        window.workflow_page, window.equipment_page,
        window.yaml_build_page.model.to_dict())
    out_path = OUT_DIR / OUT_NAME
    project_config.save_config(config, out_path)

    # verify 1: reload through the real project loader
    back = project_config.load_config(out_path)
    probe = make_window()
    project_config.apply_config(
        back, probe.workflow_page, probe.equipment_page,
        probe.yaml_build_page.model)
    probe.workflow_page.set_mode("Virtual")
    cases = back.get("test_workflow", {}).get("ict_test_cases", [])
    fct_cases = back.get("test_workflow", {}).get("fct_test_cases", [])
    rails = back.get("test_workflow", {}).get(
        "power_rails_up_sequence", {}).get("rails", [])
    state = back.get("yaml_build_state") or {}
    channels = state.get("channel_allocation") or {}
    alloc_power = channels.get("power") or []
    alloc_clock = channels.get("clock") or []
    alloc_gpio = channels.get("gpio") or []
    eq_state = state.get("equipment_config") or {}
    eq_channels = eq_state.get("channels") or {}
    eq_power = eq_channels.get("power") or []
    eq_clock = eq_channels.get("clock") or []
    eq_rails = (eq_channels.get("rails") or {}).get("rows") or []

    # verify 2: run the full flow headless in Virtual mode
    log_lines: list[str] = [
        f"# M180 96317 ICT virtual run - {started}",
        f"# yaml: {out_path.relative_to(ROOT)}",
        f"# ict cases: {len(cases)}, fct cases: {len(fct_cases)}, "
        f"rails: {len(rails)}",
        f"# channel allocation: power {len(alloc_power)}, "
        f"clock {len(alloc_clock)}, gpio {len(alloc_gpio)}",
        f"# node-04 rows: power {len(eq_power)}, clock {len(eq_clock)}, "
        f"rails {len(eq_rails)}",
    ]
    verdict, rows = run_virtual_demo(probe, log_lines)
    enabled = sum(1 for c in cases if c.get("enable", True))
    test_rows = [row for row in rows if row[1] != "op"]
    op_rows = [row for row in rows if row[1] == "op"]
    passed = sum(1 for row in test_rows if row[4] == "PASS")
    failed = [row for row in rows if row[4] in ("FAIL", "Error")]

    # M184 gate 1: a PSU station carries no adapter GoStop, and exactly
    # one Power On DUT (the prompt follows the source, so the old
    # MessageGoStop row is gone).
    if any(str(c.get("name", "")).startswith("MessageGoStop")
           for c in cases):
        print("[FAIL] a PSU project must not carry the adapter prompt")
        return 1
    power_on = sum(1 for c in cases
                   if str(c.get("name", "")) == "Power On DUT")
    if power_on != 1:
        print("[FAIL] a PSU project needs exactly one Power On DUT")
        return 1
    # M182 gate 2: the three design files are inside the repo and exist
    design_params = (state.get("modules") or {}).get(
        "design_input", {}).get("params", {})
    for key in ("spf_file", "net_file", "bom_file"):
        stored = str(design_params.get(key) or "")
        if "/tmp/" in stored:
            print(f"[FAIL] {key} points into a temp dir: {stored}")
            return 1
        p = Path(stored)
        resolved = p if p.is_absolute() else (ROOT / p)
        if not resolved.is_file():
            print(f"[FAIL] {key} is not a readable repo file: {stored}")
            return 1
        if ROOT.resolve() not in resolved.resolve().parents:
            print(f"[FAIL] {key} escapes the repo: {stored}")
            return 1
    # M182 gate 3: every enabled row ran with a name (no blank row)
    if any(not str(name).strip() for _r, _k, name, _m, _res in rows):
        print("[FAIL] an enabled row is blank")
        return 1
    log_lines.append("")
    log_lines.append(f"# Overall Result: {verdict}")
    log_lines.append(f"# test rows PASS: {passed}/{len(test_rows)}; "
                     f"operation rows: {len(op_rows)} Done/Recorded; "
                     f"enabled cases: {enabled}")
    if failed:
        log_lines.append(f"# failures: {len(failed)}")
        for _r, _k, name, measured, value in failed:
            log_lines.append(f"#   - {name}: {measured} -> {value}")
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    print(f"[OK] wrote {out_path}")
    print(f"     ict cases: {len(cases)}, fct cases: {len(fct_cases)}, "
          f"rails: {len(rails)}")
    print(f"     channel allocation: power {len(alloc_power)}, "
          f"clock {len(alloc_clock)}, gpio {len(alloc_gpio)}")
    print(f"     node-04 rows: power {len(eq_power)}, clock {len(eq_clock)}, "
          f"rails {len(eq_rails)}")
    print(f"[RUN] Overall Result: {verdict}")
    print("\n".join(log_lines[-max(1, len(rows) + 3):]))
    if fct_cases:
        print(f"[FAIL] the ICT-only YAML carries {len(fct_cases)} FCT rows")
        return 1
    if not alloc_power or not alloc_clock or not eq_rails:
        print("[FAIL] the reloaded YAML is missing its power / clock / "
              "rails plan")
        return 1
    if failed:
        return 1
    if verdict != "PASS" or passed != len(test_rows):
        print(f"[FAIL] test rows PASS {passed}/{len(test_rows)}, "
              f"verdict {verdict}")
        return 1
    print(f"[RUN] all {len(test_rows)} test rows PASS and "
          f"{len(op_rows)} operation rows Done/Recorded (virtual)")
    wizard.deleteLater()
    return 0


if __name__ == "__main__":
    sys.exit(main())
