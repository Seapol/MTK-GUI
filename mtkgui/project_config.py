# -*- coding: utf-8 -*-
"""Project configuration stored as a YAML file.

One YAML file per product / project, named

    ProductPartNumber_CoreID_Batch_rev1.0.yaml
    e.g. MTK-DEMO-A1_10342_proto_rev1.0.yaml

It stores:
  * product information (part number, core ID, batch - the serial number
    is per-unit and therefore intentionally NOT stored)
  * the verified equipment configuration (every block of the Equipment
    page, with its connection / status information)
  * the Test Work Flow: overall flow, ICT test cases (including the
    editable per-step wait times), the power-rails up-sequence capture
    setup and the FCT message-test cases.
  * the console channels (serial / SSH) of the Test Work Flow page,
    together with their connection parameters
"""

from __future__ import annotations

import logging
import re
from datetime import datetime

import yaml

from .test_workflow_page import (
    DURATION_S,
    SAMPLE_HZ,
    _fct_kind_from_name,
)
from .engine.steps import normalize_ict_method, normalize_ict_step_name

REVISION = "1.1"
# THE single release version (user directive 2026-10-14): never
# hard-code a version string here - it comes from mtkgui.__version__
# and only a Release commit bumps it.
from mtkgui import __version__ as _RELEASE_VERSION  # noqa: E402

SOFTWARE = f"mtk-gui {_RELEASE_VERSION}"

_LOG = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# build
# --------------------------------------------------------------------------
def build_config(workflow_page, equipment_page,
                 yaml_build_state: dict | None = None):
    """Collect the current project configuration from the pages.

    Args:
        workflow_page: The Test Work Flow page.
        equipment_page: The Equipment page.
        yaml_build_state: Optional full state dict of the Yaml Build
            model (includes the parse result, channel allocation and
            the power tree draft) - archived so a project YAML reload
            restores the edited Power Tree / Channel Allocation state
            instead of re-running the automatic analysis.
    """
    product = workflow_page.product_info()
    # user direction 2026-10-13: the header revision follows the Yaml
    # Build plan_version (1.x.x) when a Yaml Build state exists; the
    # legacy REVISION constant stays the fallback (scripts / no state)
    revision = str((yaml_build_state or {}).get("plan_version")
                   or "").strip() or REVISION
    config = {
        "project": {
            "software": SOFTWARE,
            "revision": revision,
            "created": datetime.now().isoformat(timespec="seconds"),
        },
        "product": {
            "part_number": product["part"],
            "core_id": product["core_id"],
            "batch": product["batch"],
            "hw_version": product.get("hw_version", ""),
            # serial number is per-unit -> excluded on purpose
        },
        "equipment": _equipment_to_yaml(equipment_page.configs),
        "console": workflow_page.multi_console.yaml_channels(
            names_only=True),
        "test_workflow": _workflow_to_yaml(workflow_page),
    }
    if yaml_build_state:
        config["yaml_build_state"] = yaml_build_state
    from .functions import project_functions
    config["project"]["functions"] = project_functions(config)
    return config


def equipment_to_yaml(configs, include_identified=False):
    """Public wrapper around :func:`_equipment_to_yaml` (M186 B/C need
    it without importing a private name)."""
    return _equipment_to_yaml(
        configs, include_identified=include_identified)


#: top-level ``equipment`` keys that are plan-level maps, never devices
PLAN_MAP_KEYS = ("measure_channels", "rail_channels")


def _equipment_to_yaml(configs, include_identified=False):
    """Equipment page configs -> plain YAML-safe structure.  The
    instrument connection (interface / address) and the parameter
    values are carried so a saved project reconnects directly (user
    direction)."""
    data = {}
    # plan-level maps (measure_channels / rail_channels) are siblings of the
    # devices, not devices: they are carried verbatim so a save -> open ->
    # save cycle keeps the engine's channel resolution intact
    plan_maps = dict(configs.get("plan_maps") or {})
    for key in PLAN_MAP_KEYS:
        if key in configs and key not in plan_maps:
            plan_maps[key] = configs[key]
    for key, cfg in configs.items():
        if key == "plan_maps" or key in PLAN_MAP_KEYS:
            continue
        entry = {"title": cfg["title"]}
        if "fields" in cfg:
            entry["fields"] = {label: value for label, value in cfg["fields"]}
        if "params" in cfg:
            entry["params"] = dict(cfg["params"])
        if "connection" in cfg:
            entry["connection"] = dict(cfg["connection"])
        # M186-FIX A: station identities travel only when the caller opts
        # in (the station save), never in a project YAML.
        if include_identified and cfg.get("identified"):
            entry["identified"] = dict(cfg["identified"])
        if "table" in cfg:
            entry["table"] = [
                {"item": item, "role": role, "status": status}
                for item, role, status in cfg["table"]
            ]
        # user direction 2026-10-17: the per-device options (the
        # third-party flash tool CLI profiles: executable, command
        # templates, output patterns, timeout) were dropped by this
        # harvest - they now travel with the project file
        if cfg.get("device_params"):
            entry["device_params"] = {
                device: dict(opts)
                for device, opts in cfg["device_params"].items()}
        # M49a §5: the grouped DUT / peripheral configs and the ATE
        # control-board DIO map travel as nested keys, so FCT steps can
        # reference them at runtime (``equipment.dut.ssh.ip`` ...).
        for group_name, group in (cfg.get("groups") or {}).items():
            entry[group_name] = dict(group)
        if cfg.get("dio"):
            entry["dio"] = dict(cfg["dio"])
        data[key] = entry
    for key, value in plan_maps.items():
        data.setdefault(key, value)
    return data


def rails_up_sequence_config(page) -> dict:
    """The power-rails up-sequence capture config of the Test Work
    Flow page (rail set + capture window + rate) in its YAML shape -
    shared by the project file save AND the Yaml Build model sync."""
    return {
        "instrument": "Keysight U2355A analog input",
        "channels": len(page.rails),
        "duration_s": round(getattr(page, "cap_end", DURATION_S)
                            - getattr(page, "cap_start", -0.5), 3),
        "pre_trigger_s": round(getattr(page, "cap_start", -0.5), 3),
        "post_trigger_s": round(getattr(page, "cap_end", DURATION_S), 3),
        "sample_rate_hz": getattr(page, "cap_rate", SAMPLE_HZ),
        "judgment": "record only - no pass/fail",
        "rails": [
            {"name": name, "nominal_v": vnom,
             "ramp_offset_s": ramp_off, "color": color}
            for name, color, vnom, ramp_off in page.rails
        ],
    }


def _workflow_to_yaml(page):
    overall_flow = []
    for r in range(page.overall.rowCount()):
        stage_item = page.overall.item(r, 1)
        enable = (page._overall_en[r]
                  if r < len(page._overall_en) else True)
        overall_flow.append({
            "stage": stage_item.text(),
            "description": stage_item.toolTip(),
            "enable": enable,          # Overall Flow EN checkbox
        })

    ict_cases = []
    for r, (step, enable, wait, timeout) in enumerate(zip(
            page.ict_steps, page.ict_enables, page.ict_waits,
            page.ict_timeouts)):
        kind, name = step[0], step[1]
        case = {
            "name": name,
            "kind": kind,          # "op" -> Done/Error; "test"/"R-GND"/
            # "Power Voltage"/"Clock Hz"/"DAQ AI" -> PASS/FAIL
            "enable": enable,
            "wait_ms": wait,
            "timeout_ms": timeout,
            "unit": step[2],
            "threshold_min": step[4],
            "threshold_max": step[5],
        }
        # operation steps carry their configuration (instruments to
        # init/reset, fixture signal + level, PSU setpoints)
        if kind == "op" and len(step) > 6 and step[6]:
            case["op_params"] = step[6]
        # node comment (P3-B2 debug feature): archived when non-empty
        comments = getattr(page, "ict_comments", None) or []
        if r < len(comments) and comments[r]:
            case["comment"] = comments[r]
        # debug breakpoint (P3-B2): archived only when set
        breakpoints = getattr(page, "ict_breakpoints", None) or set()
        if r in breakpoints:
            case["breakpoint"] = True
        ict_cases.append(case)

    rails = rails_up_sequence_config(page)

    fct_cases = []
    fct_kinds = getattr(page, "fct_kinds", None) or []
    fct_op_params = getattr(page, "fct_op_params", None) or []
    for i, (name, enable, wait, timeout) in enumerate(zip(
            page.fct_rows, page.fct_enables, page.fct_waits,
            page.fct_timeouts)):
        kind = (fct_kinds[i] if i < len(fct_kinds) else None)
        if not kind:
            kind = _fct_kind_from_name(name)
        case = {
            "name": name,
            "kind": kind,
            "enable": enable,
            "wait_ms": wait,
            "timeout_ms": timeout,
        }
        # standard-operation rows AND the B4/B5 fct_step marker rows
        # carry their configuration (non-op dicts are fct_step markers)
        if kind == "op" or (i < len(fct_op_params)
                            and isinstance(fct_op_params[i], dict)
                            and fct_op_params[i].get("fct_step")):
            if i < len(fct_op_params) and fct_op_params[i]:
                case["op_params"] = fct_op_params[i]
        # node comment (P3-B2 debug feature): archived when non-empty
        fct_comments = getattr(page, "fct_comments", None) or []
        if i < len(fct_comments) and fct_comments[i]:
            case["comment"] = fct_comments[i]
        # debug breakpoint (P3-B2): archived only when set
        fct_breakpoints = getattr(page, "fct_breakpoints", None) or set()
        if i in fct_breakpoints:
            case["breakpoint"] = True
        fct_cases.append(case)

    return {
        "overall_flow": overall_flow,
        "stop_if_failure": page.stop_if_fail_cb.isChecked(),
        "stop_if_any_short": page.stop_if_short_cb.isChecked(),
        "auto_sn": page.auto_sn.isChecked(),
        "retry": max(0, int(page._runner.retry_count)),
        "ict_test_cases": ict_cases,
        "power_rails_up_sequence": rails,
        "fct_test_cases": fct_cases,
        # B4 §1.3: configurable FCT keyword tables (negative-wins)
        "fct_keywords": {
            "pass": list(page.fct_keyword_pass),
            "fail": list(page.fct_keyword_fail),
        },
    }


# --------------------------------------------------------------------------
# file name
# --------------------------------------------------------------------------
def _clean(text, fallback):
    """Make one filename component filesystem-safe."""
    text = re.sub(r'[\\/:*?"<>|\s]+', "-", (text or "").strip())
    return text.strip("-.") or fallback


def clean_component(text, fallback):
    """Filesystem-safe filename component (the shared naming rule;
    public API so every naming site - project save AND plan publish -
    sanitizes identically)."""
    return _clean(text, fallback)


def clean_release_component(text, fallback):
    """Release file-name component: brackets dropped, spaces/underscores
    to dashes.

    Release names carry the batch verbatim in the YAML, but brackets are
    not portable in every file system / transfer tool, so
    ``EVT (Proto-1)`` becomes ``EVT-Proto-1`` in the file name only.
    Underscores become dashes as well: ``_`` is the field separator of
    the release name, so a value that keeps one could not be parsed back.
    """
    text = re.sub(r"[()\[\]{}]", "", (text or "").strip())
    text = re.sub(r'[\s_\\/:*?"<>|]+', "-", text)
    text = re.sub(r"-{2,}", "-", text)
    return text.strip("-.") or fallback


def default_filename(config):
    """[Project Part#]_[Core ID]_[Batch#]_rev_1.x.x_Draft.yaml

    Project Part # / Core ID / Batch # come from the Design Input
    module (user direction): the values live in the archived
    yaml_build_state (modules.design_input.params); the legacy Test
    Work Flow product fields stay as fallback.  The revision is the
    Yaml Build plan_version (1.x.x).  Everything saved before a
    release is an intermediate Draft (pending debug / adjustment)."""
    product = config.get("product", {})
    state = config.get("yaml_build_state") or {}
    params = (((state.get("modules") or {})
               .get("design_input") or {}).get("params")) or {}
    part = clean_component(params.get("part_number")
                           or product.get("part_number"), "PROJECT")
    core = clean_component(params.get("product_id")
                           or product.get("core_id"), "00000")
    batch = clean_component(params.get("batch")
                            or product.get("batch"), "freebatch")
    version = clean_component(str(state.get("plan_version") or "1.0.0"),
                              "1.0.0")
    return f"{part}_{core}_{batch}_rev_{version}_Draft.yaml"


# --------------------------------------------------------------------------
# save / load
# --------------------------------------------------------------------------
def save_config(config, path):
    with open(path, "w", encoding="utf-8") as f:
        yaml.dump(config, f, sort_keys=False, allow_unicode=True,
                  default_flow_style=False, width=120)


def load_config(path):
    with open(path, encoding="utf-8") as f:
        return yaml.load(f, Loader=_FAST_LOADER)


#: YAML loader for project files (M250).  PyYAML's pure-Python scanner
#: is the whole cost of opening a project (0.47 s for the 168-row 96624
#: plan, 0.7 s for the 14k-line examples) and it blocks the GUI thread.
#: libyaml (CSafeLoader) parses the same documents ~8x faster; the
#: fallback keeps the pure-Python loader where libyaml is unavailable.
_FAST_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _clear_ict_rows(workflow_page) -> None:
    """An empty ict_test_cases list means "this plan has no ICT rows" -
    the previous project's rows must not survive a load."""
    workflow_page.ict_steps = []
    workflow_page.ict_enables = []
    workflow_page.ict_waits = []
    workflow_page.ict_timeouts = []
    workflow_page.ict_comments = []
    workflow_page.ict_breakpoints = set()
    workflow_page.ict.setRowCount(0)


def _clear_fct_rows(workflow_page) -> None:
    """Same rule for FCT: an empty list clears, it never inherits."""
    workflow_page.fct_rows = []
    workflow_page.fct_kinds = []
    workflow_page.fct_op_params = []
    workflow_page.fct_enables = []
    workflow_page.fct_waits = []
    workflow_page.fct_timeouts = []
    workflow_page.fct_comments = []
    workflow_page.fct_breakpoints = set()
    workflow_page.fct.setRowCount(0)


def _ict_step_from_yaml(c):
    """YAML ict case dict -> step tuple (op steps carry op_params).

    Legacy projects store the R-GND method as "Static Impedance"; the
    name and kind are normalized on load so old YAML keeps working.
    """
    kind = normalize_ict_method(str(c.get("kind", "test")))
    step = (kind,
            normalize_ict_step_name(str(c.get("name", ""))),
            str(c.get("unit", "—")), "—",
            str(c.get("threshold_min", "—")),
            str(c.get("threshold_max", "—")))
    if kind == "op":
        params = c.get("op_params")
        step = step + (dict(params) if isinstance(params, dict) else None,)
    return step


def apply_config(config, workflow_page, equipment_page,
                 yaml_build_model=None, station_channels=None):
    """Restore a loaded configuration into the pages.

    Args:
        config: The loaded YAML dict.
        workflow_page: The Test Work Flow page.
        equipment_page: The Equipment page.
        yaml_build_model: Optional YamlBuildModel - a stored
            ``yaml_build_state`` section (saved by build_config) is
        station_channels: Optional station console channels (name + kind
            + params) - project console entries carrying a ``name``
            resolve through them (M186 C).
            restored into it (parse result, channel allocation, power
            tree draft, ...).
    """
    product = config.get("product", {})
    workflow_page.part_edit.setText(
        str(product["part_number"])
        if product.get("part_number") is not None else "")
    workflow_page.core_edit.setText(
        str(product["core_id"])
        if product.get("core_id") is not None else "")
    if product.get("batch") is not None:
        batch = str(product["batch"])
        workflow_page.batch_edit.setText(
            "" if batch == "freebatch" else batch)
    else:
        workflow_page.batch_edit.setText("")
    # serial: filled from the YAML node when the project carries one
    # (otherwise blank); never touched outside a YAML load
    serial = product.get("serial")
    workflow_page.serial_edit.setText(
        "" if serial is None else str(serial))

    # Overall Flow stop policies (defaults: stop on failure = False,
    # stop on any short = True)
    tw = config.get("test_workflow", {})
    if "stop_if_failure" in tw:
        workflow_page.stop_if_fail_cb.setChecked(
            bool(tw["stop_if_failure"]))
    if "stop_if_any_short" in tw:
        workflow_page.stop_if_short_cb.setChecked(
            bool(tw["stop_if_any_short"]))
    if "auto_sn" in tw:
        workflow_page.auto_sn.setChecked(bool(tw["auto_sn"]))

    # basic fault-policy step retry (0 = off, engine default);
    # set_retry() normalizes and records the "yaml" source for tracing
    if "retry" in tw:
        workflow_page._runner.set_retry(tw["retry"], source="yaml")

    # Overall Flow stage enable states (ICT / FCT EN checkboxes)
    stages = config.get("test_workflow", {}).get("overall_flow", [])
    if stages:
        workflow_page.set_overall_en(
            [bool(s.get("enable", True)) for s in stages])

    # power rails are fully YAML-defined: the rail set (name / nominal
    # / ramp offset / color) rebuilds the waveform checkboxes
    pr = config.get("test_workflow", {}).get("power_rails_up_sequence", {})
    # a saved 0.0 nominal is a parse miss, not a real 0 V rail: fall back
    # to the voltage carried by the net name (12V_DECT_1 -> 12.0) - the
    # same rule the Yaml Build rail sync uses, so a project saved before
    # the fix loads with its nominal repaired
    from .gui.yamlbuild.ict_sequence import expected_voltage
    rails = []
    for r in (pr.get("rails") or []):
        name = str(r.get("name", ""))
        vnom = float(r.get("nominal_v") or 0.0)
        if not vnom:
            vnom = expected_voltage(name) or 0.0
        rails.append((name, str(r.get("color", "#64748b")), vnom,
                      float(r.get("ramp_offset_s") or 0.0)))
    workflow_page.set_rails(rails)
    workflow_page.set_capture_settings(
        duration_s=pr.get("duration_s"),
        rate_hz=pr.get("sample_rate_hz"))

    # B4 §1.3: FCT keyword tables (negative-wins) restore
    fct_kw = config.get("test_workflow", {}).get("fct_keywords") or {}
    if isinstance(fct_kw, dict):
        if isinstance(fct_kw.get("pass"), list) and fct_kw["pass"]:
            workflow_page.fct_keyword_pass = [str(k)
                                              for k in fct_kw["pass"]]
        if isinstance(fct_kw.get("fail"), list) and fct_kw["fail"]:
            workflow_page.fct_keyword_fail = [str(k)
                                              for k in fct_kw["fail"]]

    # per-step enable / wait / timeout for ICT. The step list itself
    # (name / kind / unit / thresholds) is rebuilt from the YAML so a
    # project file can expand aggregate tests into individual nets.
    cases = config.get("test_workflow", {}).get("ict_test_cases", [])
    if cases:
        try:
            workflow_page.ict_steps = [_ict_step_from_yaml(c)
                                       for c in cases]
            workflow_page.ict.setRowCount(len(workflow_page.ict_steps))
            workflow_page.ict_enables = [
                bool(c.get("enable", True)) for c in cases]
            workflow_page.ict_waits = [
                max(0, min(9999, int(c.get("wait_ms", 100))))
                for c in cases]
            workflow_page.ict_timeouts = [
                max(1000, int(c.get("timeout_ms", 5000)))
                for c in cases]
            # node comments (P3-B2 debug feature); empty = no comment
            workflow_page.ict_comments = [
                str(c.get("comment") or "") for c in cases]
            # debug breakpoints (P3-B2 debug feature); old YAML files
            # without the flag load with an empty breakpoint set
            workflow_page.ict_breakpoints = {
                r for r, c in enumerate(cases)
                if bool(c.get("breakpoint"))}
        except (TypeError, ValueError):
            pass
        else:
            workflow_page._fill_ict(placeholder=True)
    elif "ict_test_cases" in (config.get("test_workflow") or {}):
        # the file declares an EMPTY ICT stage: clear the previous
        # project's rows instead of leaving them armed and runnable
        _clear_ict_rows(workflow_page)

    # per-step enable / wait / timeout for FCT. The row list (name /
    # justification) is rebuilt from the YAML so a project file can
    # carry different FCT test cases than the hard-coded defaults.
    fct_cases = config.get("test_workflow", {}).get("fct_test_cases", [])
    # unified model (M27 P1): EVERY load path normalizes legacy cases
    # BEFORE the table renders - a "(wait)" pre-step merges into its
    # following step (one row per FCT step).  This must run on the plain
    # File > Load Yaml path too, not only the block-07 apply path.
    from .gui.yamlbuild.fct_build import normalize_fct_cases
    fct_declared = "fct_test_cases" in (config.get("test_workflow") or {})
    fct_cases = normalize_fct_cases(fct_cases)
    if fct_cases:
        try:
            workflow_page.fct_rows = [
                str(c.get("name", "")) for c in fct_cases]
            workflow_page.fct.setRowCount(len(workflow_page.fct_rows))
            workflow_page.fct_enables = [
                bool(c.get("enable", True)) for c in fct_cases]
            workflow_page.fct_kinds = [
                str(c.get("kind") or _fct_kind_from_name(
                    str(c.get("name", ""))))
                for c in fct_cases]
            workflow_page.fct_op_params = [
                dict(c["op_params"])
                # op rows AND the B4/B5 fct_step marker rows both carry
                # op_params - dropping non-op dicts breaks the runner
                # routing (op_params.fct_step)
                if isinstance(c.get("op_params"), dict) else None
                for c in fct_cases]
            workflow_page.fct_waits = [
                max(0, min(9999, int(c.get("wait_ms", 100))))
                for c in fct_cases]
            workflow_page.fct_timeouts = [
                max(1000, int(c.get("timeout_ms", 5000)))
                for c in fct_cases]
            # node comments (P3-B2 debug feature); empty = no comment
            workflow_page.fct_comments = [
                str(c.get("comment") or "") for c in fct_cases]
            # debug breakpoints (P3-B2 debug feature); old YAML files
            # without the flag load with an empty breakpoint set
            workflow_page.fct_breakpoints = {
                r for r, c in enumerate(fct_cases)
                if bool(c.get("breakpoint"))}
        except (TypeError, ValueError):
            pass
        else:
            workflow_page._fill_fct_all()
    elif fct_declared:
        _clear_fct_rows(workflow_page)

    equipment = config.get("equipment")
    if equipment:
        equipment_page.configs = _equipment_from_yaml(equipment)
        # M49a §4: Loading a yaml auto-fills every hardware config and
        # resets the project-scoped connection / self-test state.
        refresh = getattr(equipment_page, "refresh_from_configs", None)
        if callable(refresh):
            refresh()

    # console channels defined by the project. A present 'console'
    # section only selects which station tabs auto-connect; the tab
    # set itself is owned by Equipment / station config and is never
    # removed by a project file.
    mc = workflow_page.multi_console
    if "console" in config:
        mc.apply_yaml_channels(config["console"] or [],
                               station_channels=station_channels)
    mc.ensure_station_channels()

    # Yaml Build model state (parse result / channel allocation /
    # power tree draft / module params): restored when the project
    # file carries a yaml_build_state section (older files: skipped)
    state = config.get("yaml_build_state")
    if yaml_build_model is not None and isinstance(state, dict):
        yaml_build_model.apply_state(state)
    # m118 (the m114 defect): the shipped project files carry their FCT
    # rows in test_workflow.fct_test_cases while yaml_build_state holds
    # an EMPTY list - the stored list is the one source of truth, so seed
    # the model from it instead of rebuilding rows from the config.
    if yaml_build_model is not None and not yaml_build_model.get_fct_test_cases():
        stored = config.get("test_workflow", {}).get("fct_test_cases") or []
        if stored:
            yaml_build_model.set_fct_test_cases(stored)
            _LOG.info("FCT sequence restored: %d cases", len(stored))
    # user direction 2026-10-14: Product Information ALWAYS follows the
    # Design Input identity after a load (older project files carry an
    # empty product section but a full design_input state)
    sync_product_identity(config, workflow_page, yaml_build_model)


def sync_product_identity(config, workflow_page,
                          yaml_build_model=None) -> None:
    """Product Information <- Design Input identity (the single
    part-number source, user direction 2026-10-14), with the legacy
    ``product`` section and the published ``plan`` section as
    fallbacks.  A published plan yaml (plan.core_id / plan.part_number,
    no yaml_build_state / product sections) therefore auto-fills the
    Product Information fields on load.  The serial number stays
    untouched (per-unit manual input)."""
    params = {}
    if yaml_build_model is not None:
        params = yaml_build_model.get_params("design_input") or {}
    product = config.get("product", {}) if isinstance(config, dict) \
        else {}
    plan = (config.get("plan") or {}) if isinstance(config, dict) \
        else {}

    def pick(design_key: str, product_key: str, plan_key: str) -> str:
        value = str(params.get(design_key) or "").strip()
        if value:
            return value
        legacy = product.get(product_key)
        if legacy is not None and str(legacy).strip():
            return str(legacy)
        planned = plan.get(plan_key)
        return "" if planned is None else str(planned)

    part = pick("part_number", "part_number", "part_number")
    core = pick("product_id", "core_id", "core_id")
    batch = str(params.get("batch")
                or product.get("batch")
                or plan.get("batch") or "")
    hw_version = pick("hw_version", "hw_version", "hw_version")
    workflow_page.part_edit.setText(part)
    workflow_page.core_edit.setText(core)
    workflow_page.batch_edit.setText("" if batch == "freebatch"
                                     else batch)
    workflow_page.hw_edit.setText(hw_version)


def _equipment_from_yaml(data):
    """YAML structure -> the dict shape the Equipment page expects
    (connection / parameter values included)."""
    configs = {}
    plan_maps = {}
    for key, entry in data.items():
        if key in PLAN_MAP_KEYS or not isinstance(entry, dict):
            # plan-level maps are not device groups (see _equipment_to_yaml)
            plan_maps[key] = entry
            continue
        cfg = {"title": entry.get("title", key)}
        if entry.get("fields"):
            cfg["fields"] = [(label, value)
                             for label, value in entry["fields"].items()]
        if entry.get("params"):
            cfg["params"] = dict(entry["params"])
        if entry.get("connection"):
            cfg["connection"] = dict(entry["connection"])
        if entry.get("table"):
            cfg["table"] = [(row["item"], row["role"], row["status"])
                            for row in entry["table"]]
        if entry.get("device_params"):
            cfg["device_params"] = {
                device: dict(opts)
                for device, opts in entry["device_params"].items()}
        # M186-FIX A: the station identity is restored as its own key, never
        # as an arbitrary group (a group would lose / misplace it).
        if entry.get("identified"):
            cfg["identified"] = dict(entry["identified"])
        # M49a §5: nested group keys (dut.ssh / peripherals.router / ...)
        # and the ATE control-board DIO map are restored as groups.
        reserved = {"title", "fields", "params", "connection", "table",
                    "device_params", "identified"}
        groups = {key: dict(value)
                  for key, value in entry.items()
                  if key not in reserved and isinstance(value, dict)
                  and key != "dio"}
        if groups:
            cfg["groups"] = groups
        if isinstance(entry.get("dio"), dict):
            cfg["dio"] = dict(entry["dio"])
        configs[key] = cfg
    if plan_maps:
        configs["plan_maps"] = plan_maps
    return configs
