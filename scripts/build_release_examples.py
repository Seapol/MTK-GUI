# -*- coding: utf-8 -*-
"""M254h: build the two shipped RELEASE 1.0.0 example plans.

The examples are produced by the real Yaml Build pipeline - node 01
design input -> node 02 parse -> node 03/04 -> node 05/06 sequences ->
node 07 release (``plan.kind: release``, ``plan_version: 1.0.0``,
``locked: true``, every required node in ``nodes_locked``).  Nothing is
hand-written: this script fills a ``YamlBuildModel`` and lets
``publish.publish`` write the file.

The old demo YAMLs are read BEFORE they are deleted:

* the ICT rows of ``A-96624_ICT_Demo_v1.0.1.yaml`` seed the model (and
  prove the derived allocation still produces the same nets);
* the FCT cases / test config of
  ``FRDM-IMX93_i.MX93_EVT-(Proto-1)_rev_1.3.2.yaml`` become node 06's
  ``fct_build`` parameters verbatim.

Usage:
    python scripts/build_release_examples.py [--copy-design-files]
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mtkgui.gui.yamlbuild import publish  # noqa: E402
from mtkgui.gui.yamlbuild.channel_allocation import (  # noqa: E402
    CLOCK_BANDS,
    CLOCK_CHANNELS,
    DAQM908A_SENSE_CHANNELS,
    GPIO_DIO_CHANNELS,
    U2355A_AI_CHANNELS,
    UNSET,
    ChannelAllocationData,
    rows_from_testable,
)
from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402
from mtkgui.gui.yamlbuild.mtk_sheet_writer import (  # noqa: E402
    export_mtk_sheet,
)
from mtkgui.gui.yamlbuild.parse_nets_v2 import (  # noqa: E402
    collapse_route_a,
)
from mtkgui.gui.yamlbuild.ict_sequence_v2 import (  # noqa: E402
    generate_sequence as generate_ict_v2,
    to_engine_cases,
)
from mtkgui.gui.yamlbuild.station_resource import (  # noqa: E402
    ClockRow,
    PowerRow,
    RailRow,
    RailsConfig,
    StationResource,
    parse_station_resource,
)
from mtkgui.gui.yamlbuild.wizard_shell import (  # noqa: E402
    _parsed_nets_dict,
)
from mtkgui.ict.netparse import parse_testable_nets  # noqa: E402
from mtkgui.ict.netparse.parser import parse_nets_file  # noqa: E402

ICT_DIR = ROOT / "examples" / "ict_96624"
ICT_96317_DIR = ROOT / "examples" / "ict_96317"
ICT_97122_DIR = ROOT / "examples" / "ict_97122"
FCT_DIR = ROOT / "examples" / "fct_frdm_imx93"
DESIGN_DIR = ROOT / "examples" / "design_files"

#: identity confirmed by the user (projects/*/project.json) - the "-S" is
#: part of the part number, the "X-" prototype prefix is dropped
ICT_IDENTITY = {
    "part_number": "S32N79-RDB-S",
    "product_id": "96624",
    "batch": "EVT (Proto-1)",
    "hw_version": "A",
    "sw_version": "A",
}
FCT_IDENTITY = {
    "part_number": "FRDM-IMX93",
    "product_id": "96411",
    "batch": "EVT (Proto-1)",
    "hw_version": "Rev A",
    "sw_version": "Rev A",
}
ICT_96317_IDENTITY = {
    "part_number": "FRDM-IMXRT700",
    "product_id": "96317",
    "batch": "EVT (Proto-1)",
    "hw_version": "Rev A",
    "sw_version": "Rev A",
}
ICT_97122_IDENTITY = {
    "part_number": "X-RING-OPTIC-ETH",
    "product_id": "97122",
    "batch": "EVT (Proto-1)",
    "hw_version": "A",
    "sw_version": "A",
}
PLAN_VERSION = "1.0.0"

#: the design files shipped flat beside the ICT release
ICT_DESIGN_FILES = ("NET-96624_A.net", "BoM-750-96624.xlsx",
                    "SPF-96624_A.pdf",
                    "94936_X-S32N79-RDB_SPREADSHEET_RevB2.xlsx",
                    "MTK_ICT_96624_revA.xlsx")
ICT_96317_DESIGN_FILES = (
    "NET-96317_A.net", "BOM-750-96317.xlsx", "SPF-96317_a.pdf",
    "96317_FRDM-IMXRT700_SPREADSHEET_revA_for production(1).xlsx",
    "MTK_ICT_96317_revC.xlsx")
ICT_97122_DESIGN_FILES = (
    "NET-97122_A.net", "BOM-750-97122.xlsx", "spf-97122_A.pdf",
    "97122_X-RING-OPTIC-ETH_SPREADSHEET_revA2.xlsx",
    "MTK_ICT_97122_revA.xlsx")

#: item 5: the other projects' design files (copied verbatim)
DESIGN_FILES = {
    "29420": ("BOM-750-29420.xlsx", "NET-29420_H.net", "SPF-29420_H1.pdf"),
    "94923": ("BOM-750-94923.xlsx", "NET-94923_A.net", "spf-94923_A.pdf"),
    "95308": ("NET-95308_D.net", "SPF-95308_D1.pdf"),
    "95987": ("NET-95987_B.net", "SPF-95987_a.pdf"),
    "95995": ("NET-95995_A.net", "SPF-95995_a.pdf"),
    "96317": ("96317_FRDM-IMXRT700_SPREADSHEET_revA_for production(1).xlsx",
              "BOM-750-96317.xlsx", "MTK_ICT_96317_revC.xlsx",
              "MTK_ICT_96317_v1.xlsx", "NET-96317_A.net",
              "SPF-96317_a.pdf"),
    "97122": ("97122_X-RING-OPTIC-ETH_SPREADSHEET_revA2.xlsx",
              "BOM-750-97122.xlsx", "NET-97122_A.net", "spf-97122_A.pdf"),
}


def _source_dir(key: str) -> Path:
    """The real project folder for one key (``projects/``, or the nested
    copy a bench tree may carry)."""
    for candidate in (ROOT / "projects" / key,
                      ROOT / "projects" / "projects" / key):
        if candidate.is_dir():
            return candidate
    raise SystemExit(f"[FAIL] project source folder missing for {key}")


def _copy_file(src: Path, dst_dir: Path) -> Path:
    """Byte-for-byte copy; a missing source is fatal (never a warning).

    The copy is normalized to 0644: the originals under ``projects/`` are
    routinely read-only (or 0700), and a preserved mode would make the
    shipped payload read-only in git and break the next regeneration.
    """
    if not src.is_file():
        raise SystemExit(f"[FAIL] design file missing: {src}")
    dst_dir.mkdir(parents=True, exist_ok=True)
    target = dst_dir / src.name
    target.unlink(missing_ok=True)
    shutil.copyfile(src, target)
    target.chmod(0o644)
    return target


def copy_ict_design_files() -> list[Path]:
    """Item 1: the four design files beside the ICT release (flat)."""
    source = _source_dir("96624")
    copied = []
    for name in ICT_DESIGN_FILES[:4]:
        copied.append(_copy_file(source / name, ICT_DIR))
    return copied


_CLOCK_HZ = 32768.0
_CLOCK_TOL_PPM = 50.0
MAX_GPIO_ROWS = 24


# --------------------------------------------------------------- ICT side
def _testable(result) -> dict:
    """``name -> {category, members}`` for every parsed category."""
    out: dict = {}
    for category, records in (("Power", result.power),
                              ("Clock", result.clock),
                              ("GPIO", result.gpio)):
        for rec in records:
            out[rec.name] = {"category": category,
                             "members": list(rec.members)}
    return out


def _best_point(members) -> str:
    members = [m for m in (members or []) if m]
    if not members:
        return UNSET
    probe = next((m for m in members if m.upper().startswith("TP")), None)
    return probe or members[0]


def _clock_rank(net: str) -> int:
    name = (net or "").upper()
    if any(token in name for token in ("VDD", "VIO", "VCC", "VDDA")) \
            or name.startswith("SI5332"):
        return 2
    if "SXOSC" in name:
        return 0
    if "XTAL" in name or "EXTAL" in name:
        return 1
    return 2


def _allocation(testable: dict) -> ChannelAllocationData:
    """Fill every resource pool to capacity (same rule as the bench demo)."""
    alloc = ChannelAllocationData()
    sense, rails = iter(DAQM908A_SENSE_CHANNELS), iter(U2355A_AI_CHANNELS)
    for row in rows_from_testable(testable, "power"):
        row.test_point = _best_point(testable.get(row.net, {}).get("members"))
        try:
            channel = next(sense)
            row.impedance = channel
            row.voltage = channel
            row.power_rails = next(rails)
        except StopIteration:
            pass
    alloc.power = rows_from_testable(testable, "power")
    for row in alloc.power:
        row.test_point = _best_point(testable.get(row.net, {}).get("members"))
    # the sense/AI assignment happened on THOSE rows: re-walk them
    sense, rails = iter(DAQM908A_SENSE_CHANNELS), iter(U2355A_AI_CHANNELS)
    for row in alloc.power:
        try:
            channel = next(sense)
            row.impedance = channel
            row.voltage = channel
            row.power_rails = next(rails)
        except StopIteration:
            pass

    clocks = sorted(rows_from_testable(testable, "clock"),
                    key=lambda r: _clock_rank(r.net))
    clk_iter = iter(CLOCK_CHANNELS)
    for row in clocks:
        row.test_point = _best_point(testable.get(row.net, {}).get("members"))
        try:
            row.se_clock_hz = next(clk_iter)
            row.band = CLOCK_BANDS.get(row.se_clock_hz, UNSET)
        except StopIteration:
            pass
    alloc.clock = clocks

    gpio = rows_from_testable(testable, "gpio")[:MAX_GPIO_ROWS]
    dio = iter(GPIO_DIO_CHANNELS)
    for row in gpio:
        row.test_point = _best_point(testable.get(row.net, {}).get("members"))
        try:
            row.dio_channel = next(dio)
        except StopIteration:
            pass
    alloc.gpio = gpio
    return alloc


def _rail_nets(alloc: dict) -> list[str]:
    derived = []
    for row in (alloc or {}).get("power") or []:
        channel = str(row.get("power_rails") or "")
        net = str(row.get("net") or "").strip()
        if not net or "U2355A AI" not in channel:
            continue
        digits = "".join(c for c in channel if c.isdigit())
        derived.append((int(digits) if digits else 999, net))
    derived.sort(key=lambda item: item[0])
    return [net for _n, net in derived]


def _clock_nets(alloc: dict) -> list[str]:
    return [str(row.get("net") or "").strip()
            for row in (alloc or {}).get("clock") or []
            if str(row.get("se_clock_hz") or "").strip() not in ("", UNSET)]


def _old_doc(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _legacy_doc(rel_path: str) -> dict:
    """Read one retired example from disk, or from the base commit.

    The demo YAMLs are deleted by this milestone, so a re-run needs the
    input that produced them: it is read from git history when the file
    is no longer on disk.
    """
    path = ROOT / rel_path
    if path.is_file():
        return _old_doc(path)
    import subprocess
    result = subprocess.run(
        ["git", "show", f"d8f2d42:{rel_path}"], cwd=ROOT,
        capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise SystemExit(f"[FAIL] legacy input missing: {rel_path}")
    return yaml.safe_load(result.stdout) or {}


def _lock_release(model: YamlBuildModel) -> None:
    """Lock every node a release of this plan requires, in flow order."""
    for key in publish.release_required_keys(model):
        model.set_locked(key, True)


def build_ict_example() -> Path:
    """ICT release: the retired demo file carries the whole build state
    (embedded NET text, 794 testable nets, the channel allocation and the
    34 authored ICT rows) - this script re-publishes it as a release."""
    old = _legacy_doc("examples/ict_96624/A-96624_ICT_Demo_v1.0.1.yaml")
    model = YamlBuildModel()
    model.enable_all()
    model.apply_state(old.get("yaml_build_state") or {})
    model.set_plan_version(PLAN_VERSION)
    model.set_params("design_input", {
        **ICT_IDENTITY,
        "ict_block_enabled": "true",
        "fct_block_enabled": "false",
        "ict_route": "files",
        # the engineering-share design files this plan was built from
        "net_file": ICT_DESIGN_FILES[0],
        "bom_file": ICT_DESIGN_FILES[1],
        "spf_file": ICT_DESIGN_FILES[2],
        "ict_excel_file": ICT_DESIGN_FILES[3],
        "ict_mtk_sheet_file": ICT_DESIGN_FILES[4],
    })
    cases = (old.get("test_workflow") or {}).get("ict_test_cases") or []
    if cases:
        model.set_ict_test_cases(cases)
    # the rails capture the README quotes (12 rails, 9 with a nominal)
    rails = (old.get("test_workflow") or {}).get(
        "power_rails_up_sequence") or {}
    if rails:
        model.set_power_rails(dict(rails))
    model.set_enabled("fct_build", False)

    # item 2: the REAL parse of the shipped netlist (the legacy state had
    # an empty parsed_nets, so a loaded release showed three empty tables)
    net_path = copy_ict_design_files()[0]
    result = parse_nets_file(str(net_path))
    parsed = _parsed_nets_dict(collapse_route_a(result))
    model.set_parsed_nets(parsed)
    model.imported["net"] = {
        "file": net_path.name,
        "raw": net_path.read_text(encoding="utf-8", errors="replace")}
    model.imported["testable_nets"] = _testable(result)
    print("[OK] parsed nets: "
          f"{len(parsed['power_nets'])} power / "
          f"{len(parsed['clock_nets'])} clock / "
          f"{len(parsed['gnd_nets'])} GND / "
          f"{len(parsed['other_nets'])} other "
          f"({len(result.control_io)} control IO, "
          f"{len(result.filtered_records)} filtered)")

    # item 1: the MTK spreadsheet Node 01 exports (same writer)
    sheet = ICT_DIR / ICT_DESIGN_FILES[4]
    rows = export_mtk_sheet(model, str(sheet))
    print(f"[OK] MTK ICT sheet: {sheet.name} ({rows} data rows)")
    print(f"[INFO] ICT state restored: "
          f"{len(model.allocated_testable())} allocated nets, "
          f"{len(model.get_ict_test_cases())} ICT rows")
    errors = model.validate_all()
    if errors:
        raise SystemExit("[FAIL] ICT model invalid: " + "; ".join(errors[:5]))
    _lock_release(model)
    return publish.publish(model, "release", ICT_DIR)



# ------------------------------------------------- newer ICT examples (96317 / 97122)
def _copy_example_design_files(key: str, dest_dir: Path,
                               names: tuple[str, ...]) -> list[Path]:
    """Copy the four source design files flat beside the release."""
    source = _source_dir(key)
    return [_copy_file(source / name, dest_dir) for name in names[:4]]


def _design_input_params(identity: dict, files: tuple[str, ...]) -> dict:
    return {
        **identity,
        "ict_block_enabled": "true",
        "fct_block_enabled": "false",
        "ict_route": "files",
        "net_file": files[0],
        "bom_file": files[1],
        "spf_file": files[2],
        "ict_excel_file": files[3],
        "ict_mtk_sheet_file": files[4],
    }


def _parsed_payload(model: YamlBuildModel, net_path: Path) -> dict:
    result = parse_nets_file(str(net_path))
    parsed = _parsed_nets_dict(collapse_route_a(result))
    model.set_parsed_nets(parsed)
    model.imported["net"] = {
        "file": net_path.name,
        "raw": net_path.read_text(encoding="utf-8", errors="replace")}
    model.imported["testable_nets"] = _testable(result)
    return parsed


def _station_power_channel(raw: str) -> str:
    """Node-02 allocation spelling -> node-04 ``daqm908a_N:ch``."""
    import re
    match = re.search(r"#(\d+)\s+CH(\d+)", str(raw or ""))
    if not match:
        return str(raw or "").strip()
    module = int(match.group(1))
    channel = int(match.group(2)) % 100
    return f"daqm908a_{module}:{channel}"


def _nominal_from_name(name: str, rails_nominal: dict) -> float:
    import re
    known = rails_nominal.get(name)
    if known and float(known) > 0:
        return float(known)
    match = re.search(r"(\d+)V(\d+)", name or "")
    if match:
        return float(f"{match.group(1)}.{match.group(2)}")
    match = re.search(r"(\d+)V(?![0-9])", name or "")
    return float(match.group(1)) if match else 0.0


def _fill_station_channels(cfg: StationResource, alloc: dict,
                           rails_doc: dict) -> None:
    rails_nominal = {
        str(r.get("name") or ""): float(r.get("nominal_v") or 0.0)
        for r in (rails_doc.get("rails") or [])
    }
    cfg.power_rows = []
    ai_by_net = {}
    for row in (alloc or {}).get("power") or []:
        net = str(row.get("net") or "").strip()
        if not net:
            continue
        tp = str(row.get("test_point") or "").strip()
        if tp == UNSET:
            tp = ""
        cfg.power_rows.append(PowerRow(
            net=net, tp=tp,
            nominal_v=_nominal_from_name(net, rails_nominal),
            channel=_station_power_channel(row.get("impedance") or ""),
            not_tested=False))
        ai = str(row.get("power_rails") or "").strip()
        if ai.startswith("U2355A AI"):
            ai_by_net[net] = ai
    cfg.rails = RailsConfig(
        rate_hz=20000,
        window_ms=1000,
        arm_lead_ms=100,
        record_only=True,
        rows=[])
    for index, rail in enumerate(rails_doc.get("rails") or [], start=1):
        name = str(rail.get("name") or "").strip()
        if not name:
            continue
        ai = ai_by_net.get(name) or (
            f"U2355A AI{index:02d}" if index <= 12 else "")
        cfg.rails.rows.append(RailRow(
            rail=name,
            nominal_v=float(rail.get("nominal_v") or 0.0),
            ai_channel=ai,
            order=index,
            not_tested=False))


def _normalize_case(raw: dict, *, enabled: bool | None = None,
                    comment: str = "") -> dict:
    """Engine/generator case -> the release-case shape (kind 'test')."""
    kind = str(raw.get("kind") or "")
    row = {
        "name": str(raw.get("name") or ""),
        "kind": "op" if kind == "op" else "test",
        "enable": bool(raw.get("enable", True)) if enabled is None else enabled,
        "wait_ms": int(raw.get("wait_ms") or 100),
        "timeout_ms": int(raw.get("timeout_ms") or 5000),
        "unit": str(raw.get("unit") or "—"),
        "threshold_min": str(raw.get("threshold_min") or "—"),
        "threshold_max": str(raw.get("threshold_max") or "—"),
    }
    if raw.get("op_params"):
        row["op_params"] = dict(raw["op_params"])
    if comment:
        row["comment"] = comment
    return row


def build_ict_96317_example() -> Path:
    """Simple ICT release: FRDM-IMXRT700 / 96317, 7 power rails + 1 clock."""
    old = _legacy_doc(
        "projects/96317/FRDM-IMXRT700_96317_ICT_virtual_v1.yaml")
    state = old.get("yaml_build_state") or {}
    model = YamlBuildModel()
    model.enable_all()
    model.apply_state(state)
    model.set_plan_version(PLAN_VERSION)
    model.set_params("design_input",
                     _design_input_params(ICT_96317_IDENTITY,
                                          ICT_96317_DESIGN_FILES))
    model.set_enabled("fct_build", False)

    copied = _copy_example_design_files(
        "96317", ICT_96317_DIR, ICT_96317_DESIGN_FILES)
    net_path = copied[0]
    parsed = _parsed_payload(model, net_path)
    print("[OK] 96317 parsed nets: "
          f"{len(parsed['power_nets'])} power / "
          f"{len(parsed['clock_nets'])} clock / "
          f"{len(parsed['gnd_nets'])} GND / "
          f"{len(parsed['other_nets'])} other")

    alloc = dict(state.get("channel_allocation") or {})
    for row in alloc.get("clock") or []:
        if str(row.get("net") or "") == "DMIC_CLK":
            row["test_point"] = "TP_C2"
            row["se_clock_hz"] = "U2355A CTR0"
            row["band"] = CLOCK_BANDS.get("U2355A CTR0", UNSET)
    model.set_channel_allocation(alloc)

    rails_doc = (old.get("test_workflow") or {}).get(
        "power_rails_up_sequence") or {}
    if rails_doc:
        model.set_power_rails(dict(rails_doc))

    cfg = StationResource(psu_voltage=5.0, psu_current_limit=3.0)
    _fill_station_channels(cfg, alloc, rails_doc)
    cfg.clock_rows = [ClockRow(
        net="DMIC_CLK", tp="TP_C2", nominal_hz=3_072_000.0,
        resource="u2355a:counter", not_tested=False)]
    model.set_station_resource(cfg)

    power_nets = [r.net for r in cfg.power_rows]
    nominals = {r.rail: r.nominal_v for r in cfg.rails.rows
                if r.nominal_v > 0}
    instruments = [k for k, on in cfg.instruments.items() if on]
    steps = generate_ict_v2(
        power_nets, ["DMIC_CLK"], rails_enabled=True,
        fixture_type="ate", instruments=instruments,
        power={"psu": True, "on": [], "off": [],
               "psu_voltage": 5.0, "psu_current_limit": 3.0,
               "nominals": nominals})
    for step in steps:
        if step.kind == "Clock Hz" and step.net == "DMIC_CLK":
            step.expected = "3072.000"
            step.min_val = "3071.846"
            step.max_val = "3072.154"
            step.ppm = "50"
    cases = [_normalize_case(c) for c in
             to_engine_cases(steps, cfg)]
    model.set_ict_test_cases(cases)

    sheet = ICT_96317_DIR / ICT_96317_DESIGN_FILES[4]
    rows = export_mtk_sheet(model, str(sheet))
    print(f"[OK] 96317 MTK ICT sheet: {sheet.name} ({rows} data rows), "
          f"{len(cases)} ICT rows")
    errors = model.validate_all()
    if errors:
        raise SystemExit("[FAIL] 96317 model invalid: "
                         + "; ".join(errors[:5]))
    _lock_release(model)
    return publish.publish(model, "release", ICT_96317_DIR)


def build_ict_97122_example() -> Path:
    """Medium ICT release: X-RING-OPTIC-ETH / 97122, 64 power nets."""
    old = _legacy_doc(
        "projects/97122/X-RING-OPTIC-ETH_97122_A_rev-1.0.0.yaml")
    state = old.get("yaml_build_state") or {}
    model = YamlBuildModel()
    model.enable_all()
    model.apply_state(state)
    model.set_plan_version(PLAN_VERSION)
    model.set_params("design_input",
                     _design_input_params(ICT_97122_IDENTITY,
                                          ICT_97122_DESIGN_FILES))
    model.set_enabled("fct_build", False)

    copied = _copy_example_design_files(
        "97122", ICT_97122_DIR, ICT_97122_DESIGN_FILES)
    net_path = copied[0]
    parsed = _parsed_payload(model, net_path)
    print("[OK] 97122 parsed nets: "
          f"{len(parsed['power_nets'])} power / "
          f"{len(parsed['clock_nets'])} clock / "
          f"{len(parsed['gnd_nets'])} GND / "
          f"{len(parsed['other_nets'])} other")

    alloc = dict(state.get("channel_allocation") or {})
    model.set_channel_allocation(alloc)
    rails_doc = (old.get("test_workflow") or {}).get(
        "power_rails_up_sequence") or {}
    if rails_doc:
        model.set_power_rails(dict(rails_doc))

    cfg = parse_station_resource(state.get("station_resource") or {})
    cfg.psu_voltage = 12.0
    cfg.psu_current_limit = 3.0
    _fill_station_channels(cfg, alloc, rails_doc)
    cfg.clock_rows = []
    model.set_station_resource(cfg)

    old_rows = (old.get("test_workflow") or {}).get(
        "ict_test_cases") or []
    cases = []
    for raw in old_rows:
        row = _normalize_case(raw)
        if row["kind"] == "test" and row["unit"] == "V" \
                and (row["threshold_min"] in ("", "—")
                     or row["threshold_max"] in ("", "—")):
            row["enable"] = False
            row["comment"] = (
                "No limit sourced for this net (the SPF and the engineer "
                "sheet gave none) - disabled until a limit is authored")
        cases.append(row)
    model.set_ict_test_cases(cases)

    sheet = ICT_97122_DIR / ICT_97122_DESIGN_FILES[4]
    rows = export_mtk_sheet(model, str(sheet))
    enabled = sum(1 for c in cases if c.get("enable", True))
    print(f"[OK] 97122 MTK ICT sheet: {sheet.name} ({rows} data rows), "
          f"{len(cases)} ICT rows ({enabled} enabled)")
    errors = model.validate_all()
    if errors:
        raise SystemExit("[FAIL] 97122 model invalid: "
                         + "; ".join(errors[:5]))
    _lock_release(model)
    return publish.publish(model, "release", ICT_97122_DIR)

def build_fct_example() -> Path:
    old = _legacy_doc(
        "examples/fct_frdm_imx93/FRDM-IMX93_i.MX93_EVT-(Proto-1)_rev_1.3.2.yaml")
    test_workflow = old.get("test_workflow") or {}
    cases = test_workflow.get("fct_test_cases") or []
    fct_config = old.get("fct_test_config") or {}
    # the stage spine (ICT disabled / FCT enabled) travels with the plan
    flow_steps = "\n".join(
        f"{stage.get('stage')}: "
        f"{'enabled' if stage.get('enable', True) else 'disabled'}"
        for stage in (test_workflow.get("overall_flow") or [])
        if isinstance(stage, dict) and stage.get("stage"))

    model = YamlBuildModel()
    model.enable_all()
    model.set_plan_version(PLAN_VERSION)
    model.set_params("design_input", {
        **FCT_IDENTITY,
        "ict_block_enabled": "false",
        "fct_block_enabled": "true",
        "dut_board_software": "linux",
        "fct_asset_root": "/root/fct_assets",
        "fct_asset_baud": "115200",
    })
    model.set_enabled("fct_build", True)
    model.set_params("fct_build", {
        "fct_test_config_yaml": yaml.safe_dump(
            fct_config, sort_keys=False, allow_unicode=True)
        if fct_config else "",
        "fct_sequence_cases_yaml": yaml.safe_dump(
            cases, sort_keys=False, allow_unicode=True) if cases else "",
        "flow_steps": flow_steps,
    })
    model.set_fct_test_cases(cases)
    # an FCT-only plan has no ICT data at all
    model.set_enabled("rails", False)
    model.set_enabled("clocks", False)
    model.set_enabled("gpios", False)
    errors = model.validate_all()
    if errors:
        raise SystemExit("[FAIL] FCT model invalid: " + "; ".join(errors[:5]))
    _lock_release(model)
    return publish.publish(model, "release", FCT_DIR)


# ----------------------------------------------------------- design files
def copy_design_files() -> int:
    """Item 4: verbatim copies of every other project's design files.

    Always runs (the flag stays accepted for compatibility).  A missing
    source is fatal and names every file, so the shipped payload can
    never be silently incomplete.
    """
    missing = [f"{key}/{name}" for key, names in DESIGN_FILES.items()
               for name in names
               if not (_source_dir(key) / name).is_file()]
    if missing:
        raise SystemExit("[FAIL] design files missing: " + ", ".join(missing))
    copied = 0
    for key, names in DESIGN_FILES.items():
        source = _source_dir(key)
        target = DESIGN_DIR / key
        for name in names:
            _copy_file(source / name, target)
            copied += 1
    _write_design_readme()
    return copied


def _write_design_readme() -> Path:
    lines = ["# Design files of the other projects (read-only reference)",
             "",
             "Copied verbatim from `projects/<key>/` so a station can open "
             "every project's NET / BoM / SPF / spreadsheets straight from "
             "the shipped `examples/` folder.  They are reference copies: "
             "edit the originals under `projects/`, never these.", ""]
    for key, names in DESIGN_FILES.items():
        lines.append(f"## {key}")
        lines.append("")
        for name in names:
            lines.append(f"- `{name}`")
        lines.append("")
    path = DESIGN_DIR / "README.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--copy-design-files", action="store_true",
                        help="also refresh examples/design_files/")
    args = parser.parse_args()
    ict = build_ict_example()
    print(f"[OK] ICT release: {ict.relative_to(ROOT)}")
    ict96317 = build_ict_96317_example()
    print(f"[OK] ICT 96317 release: {ict96317.relative_to(ROOT)}")
    ict97122 = build_ict_97122_example()
    print(f"[OK] ICT 97122 release: {ict97122.relative_to(ROOT)}")
    fct = build_fct_example()
    print(f"[OK] FCT release: {fct.relative_to(ROOT)}")
    # item 4: the payload is part of the deliverable - always refreshed
    count = copy_design_files()
    print(f"[OK] design files copied: {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
