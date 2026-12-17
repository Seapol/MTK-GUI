# -*- coding: utf-8 -*-
"""Yaml Build data model - the single source of truth.

All page components (block flow, YAML preview, config dialogs, Excel
exchange, publishing) read and write through this model, which makes
the diagram <-> YAML two-way sync structurally loop-free: views never
copy data between each other, they only push into the model and
refresh from its ``changed`` signal.

Disabled modules keep their parameters silently (V4.0 rule 5.2-2)
but are excluded from the effective YAML and from sequence
validation.
"""

from __future__ import annotations

import copy
import re
from datetime import datetime

import yaml

from mtkgui.engine import FIXTURE_OPS, INSTRUMENT_OPS, OP_STEPS
from mtkgui.gui.yamlbuild.channel_allocation import (
    ChannelAllocationData,
    UNSET,
    allocation_configured_ok,
)
from mtkgui.gui.yamlbuild.station_resource import (
    RESOURCE_OUT_OF_RANGE,
    StationResource,
    emit_station_resource,
    parse_station_resource,
)
from mtkgui.gui.yamlbuild.firmware_config import (
    default_firmware,
    emit_firmware,
    parse_firmware,
)
from mtkgui.gui.yamlbuild.schema import (
    MODULE_FIELDS,
    T_BOOL,
    T_FLOAT,
    T_INT,
    T_TEXT,
)
from mtkgui.gui.yamlbuild.steps_v2 import STEP_KEYS
from mtkgui.gui.yamlbuild.stages import LEGACY_MODULE_MAP, \
    LEGACY_ORDER_SWAP, NO_UI_MODULE_KEYS, REMOVED_MODULES, \
    STAGE_BY_KEY, STAGE_KEYS

_STAGE_INDEX = {key: i for i, key in enumerate(STAGE_KEYS)}


def _parse_fct_cases_param(raw) -> list | None:
    """Parse ``fct_build.fct_sequence_cases_yaml`` into case dicts.

    The module field stores the sequence as YAML text (or a list of
    text lines after a YAML round trip).  Invalid / empty text returns
    ``None`` so callers can keep the empty-list fallback.
    """
    if isinstance(raw, list):
        text = "\n".join(str(line) for line in raw)
    elif isinstance(raw, str):
        text = raw
    else:
        return None
    if not text.strip():
        return None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    if not isinstance(data, list):
        return None
    return [dict(case) for case in data if isinstance(case, dict)]

#: M37: equipment-section keys that carry a configured instrument
#: (the Equipment page device entries; anything else is host info)
_INSTRUMENT_DOC_KEYS = ("daq973a", "m908a_1", "m908a_2", "m907a",
                        "u2355a", "u_ai", "u_ctr", "psu", "psu_detail",
                        "instruments")


def _without_unset(allocation: dict) -> dict:
    """M75: drop the UNSET ("—") placeholder keys from every Channel
    Allocation row before it reaches the YAML.

    The tables keep the placeholder in memory / GUI / Excel for
    display, but the project YAML must stay lean: a row carries only
    the keys that are actually configured, so a limit edit adds exactly
    that one key (never a full cross-type row)."""
    out: dict = {}
    for kind, rows in (allocation or {}).items():
        if not isinstance(rows, list):
            out[kind] = rows
            continue
        clean: list = []
        for row in rows:
            if not isinstance(row, dict):
                clean.append(row)
                continue
            clean.append({key: value for key, value in row.items()
                          if not (isinstance(value, str)
                                  and value.strip() == UNSET)})
        out[kind] = clean
    return out


def available_ops(model, virtual: bool = False) -> set[str] | None:
    """Standard operations usable with the project's configured
    resources (M37).

    Args:
        model:   YamlBuildModel (its ``gpio_allocation`` and
                 ``_equipment_doc`` are the resource truth).
        virtual: Virtual mode -> None (no hardware is needed at all).

    Returns:
        ``None`` = every standard operation is usable, otherwise the
        set of usable operation names.
    """
    if virtual:
        return None
    equipment = dict(getattr(model, "_equipment_doc", None) or {})
    ops = set(OP_STEPS)
    # instrument Init / Reset need a configured instrument
    if not any(equipment.get(key) for key in _INSTRUMENT_DOC_KEYS):
        ops.difference_update(INSTRUMENT_OPS)
    # fixture operations need a configured fixture
    if not equipment.get("fixture"):
        ops.difference_update(FIXTURE_OPS)
    return ops


def _migrate_legacy_modules(modules: dict) -> dict:
    """Migrate legacy module entries into the current workflow list.

    Legacy ``power_dut`` (absorbed into rails by the M0 redefinition)
    hands its parameters to its successor; the successor entry stays
    FLAT (parameters at top level, the shape apply_yaml_dict
    consumes).  Item 23: projects saved with the pre-item-23 order
    (Configure Instruments before Parse nets) are swapped onto the
    canonical sequence so old files keep loading cleanly.  Returns a
    new dict; the input is untouched.

    Args:
        modules: Raw ``modules`` mapping from an incoming YAML doc.

    Returns:
        Migrated modules mapping.
    """
    out = dict(modules)
    for legacy_key, target in LEGACY_MODULE_MAP.items():
        legacy = out.pop(legacy_key, None)
        if not isinstance(legacy, dict):
            continue
        merged = dict(out.get(target) or {})
        merged.update({
            k: v for k, v in legacy.items()
            if k not in ("enabled", "stage_index", "group")})
        if target not in out:
            merged["enabled"] = bool(legacy.get("enabled", True))
        out[target] = merged
    # retired blocks drop out SILENTLY so old files keep loading
    # without errors: the FCT parse block (earlier removal) and the
    # programmer / peripherals / validate / preview_export modules
    # (2026-10-13 simplification - no runtime consumer, the Equipment
    # page owns the hardware config and every publish re-validates)
    for retired in ("fct_parse", *REMOVED_MODULES):
        out.pop(retired, None)
    # item 23 legacy order: files saved before the 02/03 swap carry
    # instruments BEFORE parse_ict - normalize that exact pair onto
    # the canonical sequence (any other order deviation still fails
    # the sequence check)
    first, second = LEGACY_ORDER_SWAP
    keys = list(out)
    if first in keys and second in keys \
            and keys.index(first) < keys.index(second):
        # swap the mapping POSITIONS (a plain value swap would keep
        # the old insertion order and still fail the sequence check)
        i, j = keys.index(first), keys.index(second)
        keys[i], keys[j] = keys[j], keys[i]
        out = {k: out[k] for k in keys}
    return out


def _clean_snippets(raw) -> list[dict]:
    """Normalize the user-defined command snippets (v2-16 B).

    Legacy / malformed entries are dropped silently; a missing key
    yields an empty list, never an error.
    """
    out: list[dict] = []
    if not isinstance(raw, list):
        return out
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        body = str(entry.get("body") or "")
        if not body.strip():
            continue
        page = str(entry.get("page") or "Linux")
        if page not in ("Linux", "Windows CLI"):
            page = "Linux"
        out.append({
            "page": page,
            "title": str(entry.get("title") or ""),
            "comment": str(entry.get("comment") or ""),
            "body": body,
        })
    return out


def _coerce(field_type: str, text: str):
    """Coerce a raw string to the field type's natural value.

    Args:
        field_type: One of the schema T_* types.
        text:       Raw stripped string.

    Returns:
        bool / int / float / str.
    """
    if field_type == T_BOOL:
        return text.lower() in ("true", "1", "yes")
    if field_type == T_INT and text:
        return int(float(text))
    if field_type == T_FLOAT and text:
        return float(text)
    return text


class YamlBuildModel:
    """Parameters + enable state of the ten fixed workflow modules.

    Attributes:
        changed: set to True by every mutation (the page connects its
                 refresh hook to model changes; kept as a plain flag
                 so the model stays Qt-free and headless-testable).
    """

    def __init__(self) -> None:
        """Initialize every module disabled by default, with its
        schema defaults (a fresh project starts from the Equipment
        base template in phase B4; until then defaults apply)."""
        self._params: dict[str, dict] = {}
        self._enabled: dict[str, bool] = {}
        self._plan_version: str = "1.0.0"
        for key in STAGE_KEYS:
            self._params[key] = {
                f.name: f.default for f in MODULE_FIELDS.get(key, ())
            }
            # global default (V4.0 rule 3.2): every module starts
            # ENABLED - new projects, fresh starts and legacy imports
            # all come up fully enabled without manual switching
            self._enabled[key] = True
        # imported design data (T7/T8): the NET file raw bytes loaded
        # by the Design Input panel (load only there) plus the formal
        # Parse Nets result - the single data source for the Channel
        # Allocation tables.
        self.imported: dict = {
            "net": {"file": "", "raw": ""},
            "testable_nets": {},   # name -> {category, members}
        }
        # T10 Channel Allocation configuration (three tables, the
        # parse-result data source; see channel_allocation.py)
        self.channel_allocation: dict = {}
        # item 24: net classification rules + SE clock / GPIO channel
        # allocations (GUI + YAML data model); the Power Tree page was
        # RETIRED (user direction) - no power_tree state is kept
        self.net_classification_rules: dict = {}
        self.se_clock_allocation: list = []
        self.gpio_allocation: list = []
        # test path complexity risk (topology-based, advisory):
        # {"thresholds": {...}, "scores": {net: {...}}}
        self.path_risk: dict = {}
        # card marks (user direction): module_key -> "star" (edited,
        # OK saved) / "check" (passed the block-09 full validation)
        self.marks: dict[str, str] = {}
        # M187: the UI visit set travels with the model state (mirrored by
        # the wizard) so a resumed draft restores the visited nodes too.
        self.visited: set[str] = {"design_input"}
        # M128: per-module completion lock.  A locked module means
        # "input / configuration finished AND validated" and unlocks
        # ``Next``; unlocking a module unlocks every module after it.
        # The flags travel with the project (YAML ``yaml_build.locks``).
        self.locks: dict[str, bool] = {}
        #: Node 07 has no lock of its own: the plan is either a working
        #: Draft or a Release.  Both fields come from ``plan`` in the
        #: loaded file and are refreshed by :meth:`mark_released`.
        self.plan_kind: str = ""
        self.plan_release_version: str = ""
        # T10-adjacent: the Test Work Flow page's power-rails capture
        # config synced into the model (user question: the configured
        # power rails MUST appear in the YAML preview / Apply)
        self.power_rails_up_sequence: dict = {}
        # M5 ICT Test Plan snapshot imported from the workbook (the
        # evidence the xlsx deliberately omits: confidence / provenance
        # / sub_class / input_rail / members) - the YAML production
        # truth survives every re-export
        self.ict_test_plan: dict = {}
        #: last import / export decision list (Event-Log mirror; never
        #: persisted - it is an operation log, not project data)
        self.testplan_sync_report: list = []
        #: M37: the project file ``equipment`` section exactly as loaded
        #: (the Equipment page owns it; the step editors read it to
        #: decide which standard operations are usable)
        self._equipment_doc: dict = {}
        #: v2-5 node 03 firmware config (nested fat/oobe shape, see
        #: firmware_config.py) - the flashing-method configuration, not
        #: the FCT flash test steps
        self.firmware_config: dict = default_firmware()
        #: v2-10 node 04 equipment config (instruments / power source /
        #: channels / rails / fixture / peripherals)
        self.station_resource: StationResource = StationResource()
        #: v2-16 B: user-defined command snippets carried by the project
        #: YAML (``yaml_build.command_snippets``); each entry is
        #: ``{page, title, comment, body}``
        self.command_snippets: list = []
        #: v2-11b node 05 engine-shape ICT sequence (one row per flat
        #: step: name / kind / enable / timeout_ms / limits / op_params)
        self.ict_test_cases: list = []
        #: v2-13 node 06 engine-shape FCT sequence (one row per flat step:
        #: name / kind / enable / wait_ms / timeout_ms / op_params.fct_step)
        self.fct_test_cases: list = []
        #: v2-12a node 02 parse result (route / gate / net-name lists in
        #: table order) - the structured field node 03/04/05 read from
        self.parsed_nets: dict = {}
        self.changed = True

    # ------------------------------------------------------------- access
    def is_enabled(self, module_key: str) -> bool:
        """Return the Enable state of one module.

        Args:
            module_key: Stage key.

        Returns:
            True when the module participates in the flow.
        """
        return self._enabled.get(module_key, False)

    def set_enabled(self, module_key: str, enabled: bool) -> None:
        """Enable / disable one module (parameters are kept either
        way - disable is silent retention, never deletion).

        Args:
            module_key: Stage key.
            enabled:    New state.
        """
        if module_key in self._enabled:
            self._enabled[module_key] = bool(enabled)
            self.changed = True

    def set_mark(self, module_key: str, mark: str) -> None:
        """Store one module's card mark ("" clears it).

        Args:
            module_key: Stage key.
            mark:       "star" / "check" / "".
        """
        if mark:
            self.marks[module_key] = mark
        else:
            self.marks.pop(module_key, None)
        self.changed = True

    # ------------------------------------------------------------ locks
    def is_locked(self, module_key: str) -> bool:
        """True when the module is locked (complete + validated)."""
        return bool(self.locks.get(module_key, False))

    def set_locked(self, module_key: str, locked: bool) -> None:
        """Lock / unlock one module."""
        if module_key not in STEP_KEYS:
            return
        if locked:
            self.locks[module_key] = True
        else:
            self.locks.pop(module_key, None)
        self.changed = True

    def reset_locks(self) -> None:
        """Unlock every module (Close Yaml / a fresh project)."""
        self.locks = {}
        self.plan_kind = ""
        self.plan_release_version = ""

    def mark_released(self) -> None:
        """Node 07 wrote a release: the plan is now a release artifact."""
        self.plan_kind = "release"
        self.plan_release_version = self._plan_version

    def is_released(self) -> bool:
        """True when the loaded / written plan is a current release.

        The revision must match too: editing 07's ``Release revision``
        without re-releasing drops back to not-released.
        """
        return (self.plan_kind == "release"
                and self.plan_release_version == self._plan_version)

    def locked_keys(self) -> tuple[str, ...]:
        """The locked stage keys, in workflow order."""
        return tuple(k for k in STEP_KEYS if self.locks.get(k))

    def module_has_content(self, module_key: str) -> bool:
        """True when the module carries anything beyond schema defaults.

        Used for the node badge: Empty (untouched) vs Edited (has
        content, still unlocked).  Locked modules always read as
        Completed.
        """
        defaults = {f.name: f.default for f in MODULE_FIELDS.get(module_key, ())}
        current = self._params.get(module_key) or {}
        for name, default in defaults.items():
            value = current.get(name, default)
            if str(value if value is not None else "").strip() != \
                    str(default if default is not None else "").strip():
                return True
        if module_key == "parse_ict":
            nets = self.parsed_nets or {}
            return bool(self.imported.get("testable_nets")) or any(
                nets.get(k) for k in
                ("power_nets", "clock_nets", "gnd_nets", "other_nets"))
        if module_key == "firmware":
            return self.firmware_config != default_firmware()
        if module_key == "equipment":
            return bool(getattr(self, "channel_allocation", {}))
        if module_key == "build_ict":
            return bool(self.ict_test_plan)
        if module_key == "build_fct":
            return bool(self.fct_test_cases)
        if module_key == "apply_save":
            return False
        return False

    def reset_to_factory(self) -> None:
        """M124: every module parameter back to its schema default.

        Close Yaml used to call ``apply_state({})``, which MERGES: a
        missing module entry simply kept the previous project's values,
        so node 01 (and every other node) still showed the old part
        number, paths and notes after the project was closed.  This is
        the explicit factory reset the GUI now calls.
        """
        for key in STAGE_KEYS:
            self._params[key] = {
                f.name: f.default for f in MODULE_FIELDS.get(key, ())
            }
            self._enabled[key] = True
        # M128: Close Yaml unlocks every module
        self.locks = {}
        # M140: the factory baseline also drops every piece of DATA a
        # project owns.  Close Yaml / loading another project used to
        # keep the previous nets, allocation, sequences, firmware and
        # equipment config, so a new project inherited them.
        self._plan_version = "1.0.0"
        self.marks = {}
        self.visited = {"design_input"}
        self.imported = {"net": {"file": "", "raw": ""},
                         "testable_nets": {}}
        self.channel_allocation = {}
        self.power_rails_up_sequence = {}
        self.net_classification_rules = {}
        self.se_clock_allocation = []
        self.gpio_allocation = []
        self.path_risk = {}
        self.ict_test_plan = {}
        self.ict_test_cases = []
        self.fct_test_cases = []
        self.parsed_nets = {}
        self.command_snippets = []
        self.firmware_config = default_firmware()
        self.station_resource = StationResource()
        self._equipment_doc = {}
        self.testplan_sync_report = []
        self.changed = True

    def get_params(self, module_key: str) -> dict:
        """Return a copy of one module's parameters.

        Args:
            module_key: Stage key.

        Returns:
            Dict of parameter name -> raw string value.
        """
        return dict(self._params.get(module_key, {}))

    def set_params(self, module_key: str, params: dict) -> None:
        """Update one module's parameters (after dialog save).

        The update merges into the schema field set, so a partial
        dict never drops fields (no field loss).

        Args:
            module_key: Stage key.
            params:     Parameter dict (name -> value); unknown names
                        are stored as-is and ignored by the schema.
        """
        if module_key in self._params:
            merged = dict(self._params[module_key])
            for name, value in (params or {}).items():
                merged[name] = value
            self._params[module_key] = merged
            self.changed = True

    def set_channel_allocation(self, data: dict) -> None:
        """Store the Channel Allocation table configuration (T10)."""
        if isinstance(data, dict):
            self.channel_allocation = data
            self.changed = True

    def get_channel_allocation(self) -> dict:
        """Return the stored Channel Allocation configuration."""
        return dict(self.channel_allocation or {})

    def allocated_testable(self) -> dict:
        """The testable nets that actually hold an instrument channel
        resource (user rule: nets left unallocated in the Channel
        Allocation tables are auto Do-Not-Test - they never enter the
        Test Work Flow sequence builder).

        A net qualifies when every channel cell of its table kind is
        assigned: power = Impedance + Voltage (the DAQM908A resources),
        clock = SE Clock Hz, gpio = DIO Channel.  The U2355A AI
        power-rails cell is a waveform-capture link only, so it is NOT
        required (M166): the AI pool holds 12 channels while a board can
        carry 55+ rails, and a rail without an AI channel still keeps its
        R-GND and voltage tests.  Nets not present in the allocation keep
        the parse result (they are not table objects)."""
        testable = self.imported.get("testable_nets") or {}
        required = {"power": ("impedance", "voltage"),
                    "clock": ("se_clock_hz",),
                    "gpio": ("dio_channel",)}
        out = {}
        for kind, keys in required.items():
            for row in (self.channel_allocation or {}).get(kind) or []:
                net = str(row.get("net") or "").strip()
                info = testable.get(net)
                if not info:
                    continue
                if all(str(row.get(k) or "").strip()
                       not in ("", UNSET, RESOURCE_OUT_OF_RANGE)
                       for k in keys):
                    out[net] = info
        return out

    def set_power_rails(self, data: dict) -> None:
        """Store the Test Work Flow page's power-rails capture config
        (rail set + capture window + rate); the capture parameters are
        mirrored into the rails module's fields (sample rate, pre /
        post trigger)."""
        if isinstance(data, dict):
            self.power_rails_up_sequence = data
            params = self._params.get("rails", {})
            for key in ("sample_rate_hz", "pre_trigger_s",
                        "post_trigger_s"):
                if key in data:
                    params[key] = str(data[key])
            self.changed = True

    def get_firmware_config(self) -> dict:
        """Return a deep copy of the node 03 firmware config."""
        return copy.deepcopy(self.firmware_config)

    def set_firmware_config(self, config: dict) -> None:
        """Store the node 03 firmware config (nested fat/oobe shape)."""
        if isinstance(config, dict):
            self.firmware_config = copy.deepcopy(config)
            self.changed = True

    def get_command_snippets(self) -> list:
        """Return a copy of the user-defined command snippets."""
        return copy.deepcopy(self.command_snippets)

    def set_command_snippets(self, items: list) -> None:
        """Store the user-defined command snippets (project YAML)."""
        if isinstance(items, list):
            self.command_snippets = _clean_snippets(items)
            self.changed = True

    def get_station_resource(self) -> StationResource:
        """Return a deep copy of the node 04 equipment config."""
        return copy.deepcopy(self.station_resource)

    def set_station_resource(self, config: StationResource) -> None:
        """Store the node 04 equipment config."""
        if isinstance(config, StationResource):
            self.station_resource = copy.deepcopy(config)
            self.changed = True

    def get_ict_test_cases(self) -> list:
        """Return a deep copy of the engine-shape ICT cases."""
        return copy.deepcopy(self.ict_test_cases)

    def set_ict_test_cases(self, cases: list) -> None:
        """Store the engine-shape ICT cases."""
        if isinstance(cases, list):
            self.ict_test_cases = copy.deepcopy(cases)
            self.changed = True

    def get_fct_test_cases(self) -> list:
        """Return a deep copy of the engine-shape FCT cases."""
        return copy.deepcopy(self.fct_test_cases)

    def set_fct_test_cases(self, cases: list) -> None:
        """Store the engine-shape FCT cases."""
        if isinstance(cases, list):
            self.fct_test_cases = copy.deepcopy(cases)
            self.changed = True

    def set_fct_sequence_cases(self, cases: list) -> None:
        """Store the FCT cases and keep the YAML text field in sync.

        Node 06's v2 panel is the single editor for the FCT sequence;
        the released plan stores that sequence in the ``fct_build``
        module field ``fct_sequence_cases_yaml``.  Writing both keeps
        Save Draft / Release and the in-memory run sequence identical.
        """
        if not isinstance(cases, list):
            return
        self.set_fct_test_cases(cases)
        params = self._params.setdefault("fct_build", {})
        params["fct_sequence_cases_yaml"] = (
            yaml.safe_dump(cases, sort_keys=False, allow_unicode=True)
            if cases else "")
        self.changed = True

    def get_parsed_nets(self) -> dict:
        """Return a deep copy of the node 02 parse result."""
        return copy.deepcopy(self.parsed_nets)

    def set_parsed_nets(self, value: dict) -> None:
        """Store the node 02 parse result."""
        if isinstance(value, dict):
            self.parsed_nets = copy.deepcopy(value)
            self.changed = True

    @property
    def plan_version(self) -> str:
        """Plan version used in the Draft/Final file naming."""
        return self._plan_version
    def set_plan_version(self, version: str) -> None:
        """Set the plan version (validated dotted string).

        Args:
            version: e.g. ``"1.0.0"``.
        """
        if re.match(r"^\d+\.\d+\.\d+$", (version or "").strip()):
            self._plan_version = version.strip()
            self.changed = True

    def project_key(self) -> str:
        """Tenant/project identity derived from the Design Input
        module (multi-tenant isolation key).

        Returns:
            ``"<product_id>_<part_number>"`` or ``"default"`` when the
            design input is still empty.
        """
        design = self._params.get("design_input", {})
        product = str(design.get("product_id", "") or "").strip()
        part = str(design.get("part_number", "") or "").strip()
        return f"{product}_{part}" if product or part else "default"

    # ------------------------------------------------- effective YAML
    def to_effective_dict(self) -> dict:
        """Build the effective YAML section: enabled modules only, in
        the fixed workflow order, plus the imported design data that
        downstream modules consume.

        Returns:
            Dict under the ``yaml_build`` key; disabled modules are
            absent (their parameters stay retained in the model).
        """
        modules: dict[str, dict] = {}
        for key in STAGE_KEYS:
            if not self._enabled.get(key):
                continue
            raw = self._params[key]
            entry: dict = {}
            for spec in MODULE_FIELDS.get(key, ()):
                value = raw.get(spec.name, spec.default)
                if spec.ftype == T_TEXT:
                    # M210: a TEXT field may carry embedded YAML / JSON
                    # (fct_test_config_yaml, fct_steps_yaml).  Only the
                    # line ENDS are trimmed: stripping each line would
                    # destroy the indentation and the block would come
                    # back unparsable after a save / load round trip.
                    text = "" if value is None else str(value)
                    lines = [ln.rstrip() for ln in text.splitlines()]
                    while lines and not lines[0].strip():
                        lines.pop(0)
                    while lines and not lines[-1].strip():
                        lines.pop()
                    entry[spec.name] = lines
                    continue
                text = "" if value is None else str(value).strip()
                entry[spec.name] = _coerce(spec.ftype, text)
            # lean YAML (user direction): NO redundant bookkeeping
            # fields (stage_index / group) - the module ORDER in the
            # mapping IS the workflow order
            modules[key] = entry
        section: dict = {
            "plan_version": self._plan_version,
            "modules": modules,
        }
        # M128: module completion locks.  Only LOCKED modules are listed
        # (an absent entry means "unlocked"), so older files and lean
        # exports stay unchanged.
        locked = {k: True for k in STEP_KEYS if self.locks.get(k)}
        if locked:
            section["locks"] = locked
        # T7/T8 design data: NET file reference + the formal Parse
        # Nets result (the Channel Allocation data source)
        net = self.imported.get("net") or {}
        if self.imported.get("testable_nets") or net.get("file"):
            design_data = {
                "net_file": net.get("file", ""),
                "testable_nets": dict(
                    self.imported.get("testable_nets", {})),
            }
            # M172: the operator kept the SPF-flagged auto-generated nets
            # testable - the override travels with the project
            if self.imported.get("spf_check_override"):
                design_data["spf_check_override"] = True
            section["design_data"] = design_data
        # T10 Channel Allocation configuration (project YAML)
        # M75: UNSET ("—") is GUI / Excel display state - it is never
        # written to the YAML, so a limit edit adds exactly its own key
        # and the rows keep their original key sets
        if self.channel_allocation:
            section["channel_allocation"] = _without_unset(
                self.channel_allocation)
        # M254h: the node-02 parse result is emitted so a released plan
        # restores the Power / Clock / Other tables when it is loaded
        # (the same hand-off nodes 04/05 consume)
        if self.parsed_nets:
            section["parsed_nets"] = copy.deepcopy(self.parsed_nets)
        if self.power_rails_up_sequence:
            section["power_rails_up_sequence"] = \
                self.power_rails_up_sequence
        # v2-5 node 03 firmware config (nested fat/oobe; disabled slots
        # collapse to ``{enabled: false}`` per the §4.6 locked shape)
        section["firmware"] = emit_firmware(self.firmware_config)
        # v2-10 node 04 equipment config
        section["station_resource"] = emit_station_resource(
            self.station_resource)
        # item 24 sections (rules / allocations); the Power Tree page
        # was RETIRED (user direction) - no power_tree section is
        # emitted, and a stale section from an old file is dropped
        if self.net_classification_rules:
            section["net_classification_rules"] = \
                self.net_classification_rules
        if self.se_clock_allocation:
            section["se_clock_allocation"] = self.se_clock_allocation
        if self.gpio_allocation:
            section["gpio_allocation"] = self.gpio_allocation
        if self.path_risk:
            section["path_risk"] = self.path_risk
        # v2-16 B: user-defined command snippets travel with the project
        if self.command_snippets:
            section["command_snippets"] = copy.deepcopy(
                self.command_snippets)
        # M5 ICT Test Plan snapshot (the evidence behind the workbook)
        if self.ict_test_plan:
            section["ict_test_plan"] = self.ict_test_plan
        # M254h-fix: the authored ICT sequence travels with the release, so
        # a loaded plan runs exactly the rows the plan was released with
        # (the run page used to re-derive them from the allocation)
        if self.ict_test_cases:
            section["ict_test_cases"] = copy.deepcopy(self.ict_test_cases)
        return {"yaml_build": section}

    def to_effective_yaml(self) -> str:
        """Serialize the effective dict to YAML text.

        Returns:
            YAML string (stable key order).
        """
        return yaml.safe_dump(
            self.to_effective_dict(), sort_keys=False, allow_unicode=True)

    # ----------------------------------------------------- YAML import
    def apply_yaml_dict(self, data: dict, validate_no_ui: bool = True,
                        ) -> list[str]:
        """Apply a parsed YAML document into the model.

        Only ``yaml_build`` documents are accepted.  Missing modules
        keep their current state; unknown parameters are ignored;
        legacy files without the section enable nothing (legacy
        compatibility is handled by :meth:`enable_all` at the import
        call site per the V4.0 compatibility rule).

        Args:
            data: Parsed YAML dict.
            validate_no_ui: Keep the schema validation for the no-UI
                legacy modules (rails/clocks/gpios).  Machine-generated
                files (the published plans) load with ``False`` - their
                empty legacy fields must not raise "Load Warnings"
                (user direction 2026-10-14); hand-edited preview text
                keeps the strict default.

        Returns:
            List of validation error strings (empty when the document
            was applied cleanly).
        """
        errors: list[str] = []
        if not isinstance(data, dict) or "yaml_build" not in data:
            return ["missing 'yaml_build' section"]
        section = data["yaml_build"] or {}
        if "equipment_config" in section:
            return ["legacy yaml_build.equipment_config is not supported; "
                    "rebuild the project in the current MTK version"]
        modules = section.get("modules") or {}
        if not isinstance(modules, dict):
            return ["'modules' must be a mapping"]
        # M128: the loaded file owns the lock state (absent = unlocked),
        # so loading another project never inherits the previous one's
        # locks.
        locks = section.get("locks") or {}
        self.locks = ({k: True for k, v in locks.items()
                       if v and k in STEP_KEYS}
                      if isinstance(locks, dict) else {})
        version = str(section.get("plan_version", "")).strip()
        if version:
            if re.match(r"^\d+\.\d+\.\d+$", version):
                self._plan_version = version
            else:
                errors.append(f"invalid plan_version {version!r}")
        # Node 07 has no lock: the file itself says whether it is a
        # working Draft or a Release, and which revision was released.
        plan = data.get("plan") or {}
        if isinstance(plan, dict):
            self.plan_kind = str(plan.get("kind") or "").strip().lower()
            self.plan_release_version = str(
                plan.get("plan_version") or "").strip()
        else:
            self.plan_kind = ""
            self.plan_release_version = ""
        # legacy (pre-M0) YAML migration FIRST, so the sequence check
        # below sees the migrated successor instead of the absorbed key
        modules = _migrate_legacy_modules(modules)
        # sequence check on the PRESENT enabled entries
        present = [k for k, v in modules.items()
                   if isinstance(v, dict)
                   and v.get("enabled", True)]
        order = [_STAGE_INDEX[k] for k in present if k in _STAGE_INDEX]
        if order != sorted(order):
            errors.append(
                "module sequence violates the fixed workflow order: "
                + ", ".join(present))
        for key, value in modules.items():
            if key not in _STAGE_INDEX:
                errors.append(f"unknown module {key!r} ignored")
                continue
            if not isinstance(value, dict):
                errors.append(f"module {key}: mapping expected")
                continue
            params = self._params[key]
            no_ui = (key in NO_UI_MODULE_KEYS) and not validate_no_ui
            for spec in MODULE_FIELDS.get(key, ()):
                if spec.name not in value:
                    continue
                raw = value[spec.name]
                if spec.ftype == T_TEXT:
                    text = "\n".join(str(ln) for ln in raw) \
                        if isinstance(raw, list) else str(raw)
                else:
                    text = "" if raw is None else str(raw)
                error = spec.validate(text)
                if error:
                    if no_ui:
                        # user direction 2026-10-14: the no-UI legacy
                        # modules (rails/clocks/gpios) load SILENTLY -
                        # their values are owned by the Test Work Flow
                        # page, warning about them on a plan load is
                        # noise (the params still restore as-is)
                        params[spec.name] = text
                        continue
                    errors.append(f"module {key}: {error}")
                    continue
                params[spec.name] = text
            enabled = bool(value.get("enabled", True))
            self._enabled[key] = enabled
        # T7/T8 design data restore (net file + parse result)
        design = section.get("design_data") or {}
        if isinstance(design, dict):
            net = self.imported.setdefault("net", {"file": "", "raw": ""})
            if design.get("net_file") is not None:
                net["file"] = str(design.get("net_file") or "")
            if isinstance(design.get("testable_nets"), dict):
                self.imported["testable_nets"] = dict(
                    design["testable_nets"])
            # M172: restore the operator's auto-generated-net override
            # (a project without the key clears any previous state)
            self.imported["spf_check_override"] = bool(
                design.get("spf_check_override"))
        # T10 Channel Allocation restore (empty / legacy: no section
        # loads blank without error)
        alloc = section.get("channel_allocation")
        if isinstance(alloc, dict):
            self.channel_allocation = alloc
        # M254h: the node-02 parse result travels with a released plan, so
        # opening the release restores the Power / Clock / Other tables
        # (an absent section keeps the model's current result)
        parsed = section.get("parsed_nets")
        if isinstance(parsed, dict):
            self.parsed_nets = parsed
        # M254h-fix: the released ICT sequence (absent = derive on load)
        ict_cases = section.get("ict_test_cases")
        if isinstance(ict_cases, list):
            self.ict_test_cases = [dict(case) for case in ict_cases
                                   if isinstance(case, dict)]
        # Node 06 FCT sequence: restore from the top-level list when
        # present, otherwise from the fct_build module field used by
        # released plans.  Without this the v2 panel opened a release
        # with an empty sequence and seeded only the two power rows.
        if "fct_build" in modules:
            fct_cases = section.get("fct_test_cases")
            if isinstance(fct_cases, list):
                self.fct_test_cases = [dict(case) for case in fct_cases
                                       if isinstance(case, dict)]
            else:
                params = self._params.get("fct_build") or {}
                parsed = _parse_fct_cases_param(
                    params.get("fct_sequence_cases_yaml"))
                self.fct_test_cases = parsed or []
        # Test Work Flow power-rails capture config restore
        pr = section.get("power_rails_up_sequence")
        if isinstance(pr, dict):
            self.power_rails_up_sequence = pr
        # v2-5 node 03 firmware config restore (legacy keys refused)
        firmware = section.get("firmware")
        if firmware is not None:
            self.firmware_config, fw_errors = parse_firmware(firmware)
            errors.extend(fw_errors)
        # v2-10 node 04 equipment config restore
        eq = section.get("station_resource")
        if isinstance(eq, dict):
            self.station_resource = parse_station_resource(eq)
        # v2-16 B: user-defined command snippets (missing / legacy key
        # loads as an empty list - never fatal)
        self.command_snippets = _clean_snippets(
            section.get("command_snippets"))
        # item 24 sections restore (empty / legacy: blank, no error);
        # a stale power_tree section from an old file is DROPPED
        # (the Power Tree page was retired)
        rules = section.get("net_classification_rules")
        if isinstance(rules, dict):
            self.net_classification_rules = rules
        se_clock = section.get("se_clock_allocation")
        if isinstance(se_clock, list):
            self.se_clock_allocation = se_clock
        gpio = section.get("gpio_allocation")
        if isinstance(gpio, list):
            self.gpio_allocation = gpio
        risk = section.get("path_risk")
        if isinstance(risk, dict):
            self.path_risk = risk
        # M5 ICT Test Plan snapshot restore (legacy files: key absent)
        plan = section.get("ict_test_plan")
        if isinstance(plan, dict):
            self.ict_test_plan = plan
        # M37: keep the project-file equipment section (the step
        # editors derive the usable standard operations from it)
        equipment = data.get("equipment")
        self._equipment_doc = (dict(equipment)
                               if isinstance(equipment, dict) else {})
        self.changed = True
        return errors

    def enable_all(self) -> None:
        """Enable every module (legacy YAML import default per the
        V4.0 compatibility rule: old files arrive all-enabled)."""
        for key in STAGE_KEYS:
            self._enabled[key] = True
        self.changed = True

    def disable_all(self) -> None:
        """Disable every module (batch context-menu action).

        Parameters are silently retained; re-enabling restores the
        flow without any data loss.
        """
        for key in STAGE_KEYS:
            self._enabled[key] = False
        self.changed = True

    # ---------------------------------------------------- validation
    def validate_module(self, module_key: str) -> list[str]:
        """Validate one module's current parameters against its
        schema (dialog save / pre-build check).

        Args:
            module_key: Stage key.

        Returns:
            List of error strings (empty when valid).  Disabled
            modules are NOT validated (they are skipped by the flow).
        """
        errors: list[str] = []
        if not self._enabled.get(module_key):
            return errors
        raw = self._params.get(module_key, {})
        for spec in MODULE_FIELDS.get(module_key, ()):
            errors.extend(
                [f"module {module_key}: {msg}"] if (
                    msg := spec.validate(raw.get(spec.name, ""))) else [])
        return errors

    def validate_all(self) -> list[str]:
        """Validate every ENABLED module in workflow order.

        Returns:
            Aggregated error list (disabled modules are skipped; the
            no-UI legacy modules rails/clocks/gpios are skipped too -
            their required fields have no fill path since their config
            dialogs were retired, the Test Work Flow page owns the
            content).
        """
        errors: list[str] = []
        for key in STAGE_KEYS:
            if key in NO_UI_MODULE_KEYS:
                continue
            errors.extend(self.validate_module(key))
        return errors

    def missing_required_modules(self) -> list[str]:
        """Return titles of required-input modules that are disabled.

        The Design Input module feeds the file naming, so a disabled
        Design Input blocks publishing.

        Returns:
            List of stage titles.
        """
        blocked = []
        if not self._enabled.get("design_input"):
            blocked.append(STAGE_BY_KEY["design_input"].title)
        return blocked

    # -------------------------------------------------- persistence
    def to_dict(self) -> dict:
        """Serialize the full model state (enabled + retained params
        of ALL modules, including disabled ones).

        Returns:
            Plain dict for the JSON state store.
        """
        return {
            "plan_version": self._plan_version,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "imported": copy.deepcopy(self.imported),
            "channel_allocation": copy.deepcopy(self.channel_allocation),
            "power_rails_up_sequence":
                copy.deepcopy(self.power_rails_up_sequence),
            "net_classification_rules":
                copy.deepcopy(self.net_classification_rules),
            "se_clock_allocation":
                copy.deepcopy(self.se_clock_allocation),
            "gpio_allocation": copy.deepcopy(self.gpio_allocation),
            "path_risk": copy.deepcopy(self.path_risk),
            "ict_test_plan": copy.deepcopy(self.ict_test_plan),
            "ict_test_cases": copy.deepcopy(self.ict_test_cases),
            "fct_test_cases": copy.deepcopy(self.fct_test_cases),
            "parsed_nets": copy.deepcopy(self.parsed_nets),
            "firmware_config": copy.deepcopy(self.firmware_config),
            "command_snippets": copy.deepcopy(self.command_snippets),
            "station_resource": emit_station_resource(
                self.station_resource),
            "marks": dict(self.marks),
            "locks": dict(self.locks),
            "plan_kind": self.plan_kind,
            "plan_release_version": self.plan_release_version,
            "visited": sorted(self.visited & set(STEP_KEYS)),
            "modules": {
                key: {
                    "enabled": self._enabled[key],
                    "params": copy.deepcopy(self._params[key]),
                } for key in STAGE_KEYS
            },
        }

    def apply_state(self, state: dict) -> None:
        """Restore a previously persisted state.

        Args:
            state: Dict as produced by :meth:`to_dict`; tolerant of
                   missing entries (defaults stay).
        """
        if not isinstance(state, dict):
            return
        # M124 / M140: a load REPLACES the project - never merge into
        # whatever was open before.  An empty state is simply the factory
        # baseline.  Every piece of project data starts from its default
        # and is then overwritten by what the file actually carries, so a
        # key the file omits can never inherit the previous project's
        # value (the FCT-only project kept the ICT project's nets before).
        self.reset_to_factory()
        if not state:
            return
        version = str(state.get("plan_version", "")).strip()
        if re.match(r"^\d+\.\d+\.\d+$", version):
            self._plan_version = version
        imported = state.get("imported") or {}
        if isinstance(imported, dict):
            net = imported.get("net")
            self.imported = {
                "net": dict(net) if isinstance(net, dict)
                else {"file": "", "raw": ""},
                "testable_nets": imported.get("testable_nets", {})
                if isinstance(imported.get("testable_nets"), dict)
                else {},
            }
        # T10 Channel Allocation (legacy states: key absent -> blank)
        alloc = state.get("channel_allocation")
        self.channel_allocation = alloc if isinstance(alloc, dict) else {}
        pr = state.get("power_rails_up_sequence")
        self.power_rails_up_sequence = (pr if isinstance(pr, dict)
                                        else {})
        # item 24 sections (legacy states: key absent -> blank)
        for key, default in (("net_classification_rules", {}),
                             ("se_clock_allocation", []),
                             ("gpio_allocation", []),
                             ("path_risk", {}),
                             ("ict_test_plan", {}),
                             ("fct_test_cases", []),
                             ("ict_test_cases", []),
                             ("parsed_nets", {}),
                             ("command_snippets", [])):
            value = state.get(key)
            if isinstance(value, type(default)):
                setattr(self, key, value)
        # v2-5 node 03 firmware config restore
        firmware = state.get("firmware_config")
        if isinstance(firmware, dict):
            self.firmware_config, _fw_errors = parse_firmware(firmware)
        # v2-10 node 04 equipment config restore
        eq = state.get("station_resource")
        if isinstance(eq, dict):
            self.station_resource = parse_station_resource(eq)
        marks = state.get("marks")
        self.marks = dict(marks) if isinstance(marks, dict) else {}
        # M128: lock state travels with the project state
        locks = state.get("locks")
        self.locks = ({k: True for k, v in locks.items()
                       if v and k in STEP_KEYS}
                      if isinstance(locks, dict) else {})
        # Node 07 release marker travels with the project state too
        self.plan_kind = str(state.get("plan_kind") or "").strip().lower()
        self.plan_release_version = str(
            state.get("plan_release_version") or "").strip()
        # M187: the UI visit set travels with the project state.
        visited = state.get("visited")
        self.visited = ({str(k) for k in visited if k in STEP_KEYS}
                        if isinstance(visited, (list, tuple, set)) else set())
        if not self.visited:
            self.visited = {"design_input"}
        modules = state.get("modules") or {}
        # legacy (pre-M0) migration: the absorbed power_dut block
        # hands its retained parameters to the rails block (04)
        legacy = modules.get("power_dut")
        if isinstance(legacy, dict) and "rails" not in modules:
            modules = dict(modules)
            modules["rails"] = {
                "enabled": legacy.get("enabled", True),
                "params": dict(legacy.get("params") or {}),
            }
        for key in STAGE_KEYS:
            entry = modules.get(key) or {}
            # absent entries = keys born AFTER the state was saved
            # (new workflow blocks): they start ENABLED per rule 3.2
            self._enabled[key] = bool(entry.get("enabled", True))
            saved = entry.get("params") or {}
            params = self._params[key]
            for spec in MODULE_FIELDS.get(key, ()):
                if spec.name in saved:
                    params[spec.name] = saved[spec.name]
        if not self.fct_test_cases:
            parsed = _parse_fct_cases_param(
                (self._params.get("fct_build") or {}).get(
                    "fct_sequence_cases_yaml"))
            if parsed:
                self.fct_test_cases = parsed
        # M59: a loaded project YAML already completed blocks 01-03 when
        # it was created - no design-file re-import on load
        self._derive_loaded_marks()
        self.changed = True

    #: M59: the star mark value (block_flow.MARK_STAR; not importable
    #: here - block_flow imports this module)
    _MARK_STAR = "star"

    def _derive_loaded_marks(self) -> None:
        """M59: derive blocks 01-03 stars from the STORED data on load.

        Only the module's OWN persisted data counts (never the design
        files on disk).  A stored mark always wins (nothing is
        overridden); a block whose data is missing / whose Channel
        Allocation validation is NOK stays unstarred, so the normal
        fresh-build flow applies.
        """
        if not self.marks.get("design_input"):
            params = self.get_params("design_input")
            has_identity = all(
                str(params.get(name) or "").strip()
                for name in ("part_number", "product_id", "batch"))
            has_design_data = bool(
                (self.imported.get("net") or {}).get("file")
                or (self.imported.get("testable_nets") or {}))
            if has_identity and has_design_data:
                self.marks["design_input"] = self._MARK_STAR
        if (not self.marks.get("parse_ict")
                and (self.imported.get("testable_nets") or {})):
            self.marks["parse_ict"] = self._MARK_STAR
        if not self.marks.get("channel_alloc"):
            # an EMPTY allocation table is not "already done" - require
            # stored rows AND the footer's capacity-aware validation
            data = ChannelAllocationData.from_dict(self.channel_allocation)
            if ((data.power or data.clock or data.gpio)
                    and allocation_configured_ok(data)):
                self.marks["channel_alloc"] = self._MARK_STAR
