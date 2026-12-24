# -*- coding: utf-8 -*-
"""Declarative field schemas for the twelve Yaml Build modules.

Every module owns an independent parameter schema (interface_spec.md
section 31): the block config dialogs, the parameter validation and
the Excel exchange are all generated from these tables, so the twelve
modules never share state and fields cannot drift between UI, YAML
and Excel.  Rack-ATE instrument parameters live ONLY in block 03
(instruments); blocks 02 and 04-06/10 reference them read-only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from mtkgui.gui.yamlbuild.stages import STAGE_BY_KEY

#: field types
T_STR = "str"
T_INT = "int"
T_FLOAT = "float"
T_BOOL = "bool"
T_CHOICE = "choice"
T_TEXT = "text"          # multiline free text (one spec entry per line)

_MAC_RE = re.compile(r"^[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}$")


@dataclass(frozen=True)
class FieldSpec:
    """One parameter field of a module.

    Attributes:
        name:     Parameter key (YAML / Excel column).
        label:    UI label.
        ftype:    One of T_STR / T_INT / T_FLOAT / T_BOOL / T_CHOICE /
                  T_TEXT.
        default:  Default value (str for T_TEXT lines joined by \n).
        required: Empty value is a validation error when True.
        minimum:  Inclusive lower bound for numeric types.
        maximum:  Inclusive upper bound for numeric types.
        choices:  Allowed values for T_CHOICE.
        multiline: T_TEXT renders a multi-line editor.
        max_lines: Upper bound of non-empty T_TEXT lines (None = no
                   limit; e.g. the 12-net power capture list).
        pattern:  Regex the string value must match (optional).
        unit:     Unit shown in the UI / Excel (informational).
        remarks:  Column for the Excel exchange.
        hidden:   True = internal bookkeeping field (persisted +
                  validated, but NOT rendered in the config dialog).
    """

    name: str
    label: str
    ftype: str = T_STR
    default: object = ""
    required: bool = False
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()
    multiline: bool = False
    max_lines: int | None = None
    pattern: str = ""
    unit: str = ""
    remarks: str = ""
    hidden: bool = False

    def validate(self, value) -> str:
        """Validate one value against this field spec.

        Args:
            value: Raw value (str from the UI / Excel).

        Returns:
            "" when valid, otherwise a human readable error message.
        """
        text = "" if value is None else str(value).strip()
        if self.ftype == T_BOOL:
            if text.lower() in ("", "false", "0", "no"):
                return "" if not self.required else \
                    f"{self.label}: value required"
            if text.lower() not in ("true", "1", "yes"):
                return f"{self.label}: boolean expected (true/false)"
            return ""
        if not text:
            return f"{self.label}: value required" if self.required else ""
        if self.ftype == T_TEXT and self.max_lines is not None:
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            if len(lines) > self.max_lines:
                return (f"{self.label}: at most {self.max_lines} entries "
                        f"allowed ({len(lines)} given)")
        if self.ftype in (T_INT, T_FLOAT):
            try:
                num = float(text)
            except ValueError:
                return f"{self.label}: number expected"
            if self.ftype == T_INT and num != int(num):
                return f"{self.label}: integer expected"
            if self.minimum is not None and num < self.minimum:
                return (f"{self.label}: {num} below minimum "
                        f"{self.minimum:g}")
            if self.maximum is not None and num > self.maximum:
                return (f"{self.label}: {num} above maximum "
                        f"{self.maximum:g}")
            return ""
        if self.ftype == T_CHOICE:
            if self.choices and text not in self.choices:
                return (f"{self.label}: must be one of "
                        f"{'/'.join(self.choices)}")
            return ""
        if self.pattern and not re.match(self.pattern, text):
            return f"{self.label}: invalid format"
        return ""


def _f(name, label, **kw) -> FieldSpec:
    return FieldSpec(name=name, label=label, **kw)


#: fixed Batch # options (P3-B2 T7): Customized and Deviation (DRQ)
#: resolve through a small dialog into the persisted string
BATCH_OPTIONS = (
    "EVT (Proto-1)",
    "DVT (Proto-2)",
    "PVT (Pilot-1)",
    "Ramp-up (Pilot-2)",
    "MP (Production)",
    "Deviation (DRQ)",
    "R&R (Return&Rework)",
    "Customized",
)
#: persisted batch prefixes for the dialog-resolved options
BATCH_CUSTOMIZED_PREFIX = "Customized: "
BATCH_DEVIATION_PREFIX = "Deviation (DRQ): "


#: Per-module field schemas (independent, per interface_spec section 31).
MODULE_FIELDS: dict[str, tuple[FieldSpec, ...]] = {
    "design_input": (
        # v2-3b: Product Part # is the ONE board-level part number source
        _f("part_number", "Product Part #", required=True,
           remarks="manual entry - persisted as the unique board-level "
                   "part number across parse / build / test / report"),
        _f("product_id", "Core ID", required=True,
           remarks="Core ID extracted from the SPF file name"),
        # FSW Revision = the WHOLE test-software package revision (not
        # the YAML revision); M126 renamed the field and made both
        # revisions a Rev A..H dropdown
        _f("sw_version", "FSW Revision", required=True,
           remarks="the whole test-software package revision"),
        _f("hw_version", "700 HW Revision", required=True,
           remarks="board revision - report metadata and the MTK ICT "
                   "Sheet file name"),
        _f("batch", "Batch #", ftype=T_CHOICE,
           choices=BATCH_OPTIONS, required=True),
        _f("ict_block_enabled", "Design Files for ICT", ftype=T_BOOL,
           default="true"),
        _f("ict_route", "ICT Input Route", ftype=T_CHOICE,
           choices=("files", "excel", "mtk_sheet"), default="files"),
        _f("ict_excel_file", "ICT Excel Spreadsheet",
           remarks="one workbook, sheet RESULTS (Route B)"),
        _f("ict_mtk_sheet_file", "MTK ICT Excel Sheet",
           remarks="the derived four-sheet workbook - Export MTK ICT "
                   "Excel Sheet writes it and its import reads limits "
                   "and test points back (Route C)"),
        _f("fct_block_enabled", "Pre-Configure for FCT", ftype=T_BOOL,
           default="true"),
        _f("dut_board_software", "DUT Board Software", ftype=T_CHOICE,
           choices=("linux", "bare_metal", "slave_daughter"),
           default="linux"),
        _f("fct_supported_tests", "FCT Supported Tests", ftype=T_TEXT,
           remarks="one supported test type per line"),
        _f("fct_asset_root", "DUT Asset Root", ftype=T_TEXT,
           default="/root/fct_assets",
           remarks="destination folder on the DUT Linux side for the "
                   "project assets/ tree (scripts, media)"),
        _f("fct_asset_baud", "Asset Transfer Baud", ftype=T_TEXT,
           default="115200",
           remarks="suggested serial rate for the asset push; the "
                   "station may adjust it later"),
        _f("spf_file", "SPF File",
           remarks="Allegro Smart PDF imported via Import SPF"),
        _f("net_file", "NET File",
           remarks="relative path + file name of the imported NET "
                   "(load only, parsed by the Parse Nets module)"),
        _f("bom_file", "BOM File",
           remarks="optional CSV/XLSX BOM (RefDes -> MPN/DNP); feeds "
                   "the Parse Nets device-role / input-rail evidence"),
        _f("assets_folder", "Assets Folder", hidden=True,
           remarks="Node 01 Generate Project Folder choice; default "
                   "<project>/assets"),
        _f("copy_builtin_assets", "Copy Built-in Assets", ftype=T_BOOL,
           default="true", hidden=True,
           remarks="copy the built-in asset template into the assets "
                   "folder on create"),
        _f("dut_report_folder", "DUT Report Folder", hidden=True,
           remarks="Node 01 choice stored in the project YAML; "
                   "default <work>/DUT_Reports/<Core ID>/runs"),
    ),
    "instruments": (
        # NOTE: the VISA addresses are OWNED by the Equipment page
        # (connection + validation live there); block 03 is a
        # status-only passthrough, so these fields are NOT required -
        # a save must never fail on values this page does not edit
        # (a successful Connect proves the address exists anyway)
        _f("psu_visa", "PSU VISA Address",
           remarks="Keysight N5747A rack PSU (managed on the "
                   "Equipment page)"),
        _f("daq_visa", "DAQ VISA Address",
           remarks="Keysight DAQ973A + DAQM908A/907A (managed on the "
                   "Equipment page)"),
        _f("dmm_visa", "DMM VISA Address",
           remarks="Keysight DMM (optional)"),
        _f("channel_alloc", "Channel Allocation", ftype=T_TEXT,
           remarks="one 'instrument:channel:signal' entry per line"),
        _f("self_test", "Instrument Self-Test", ftype=T_BOOL,
           default="true"),
    ),
    "parse_ict": (
        # internal bookkeeping: the netlist reference comes from the
        # Design Input import (single import entry - no second one)
        _f("netlist_file", "Netlist File", hidden=True),
        # Power-table Do-Not-Test flags (one net per line; edited in
        # the Parse Nets panel Power table)
        _f("power_dont_test", "Power Do Not Test Nets", ftype=T_TEXT,
           hidden=True),
    ),
    "rails": (
        # DUT power on/off sequence (moved from the legacy power_dut
        # block, M0 redefinition: block04 owns the power-up sequence)
        _f("on_voltage_v", "Power-On Voltage", ftype=T_FLOAT,
           default="5.0", required=True, minimum=0.0, maximum=60.0,
           unit="V"),
        _f("current_limit_a", "Current Limit", ftype=T_FLOAT,
           default="1.0", required=True, minimum=0.0, maximum=12.5,
           unit="A"),
        _f("on_delay_ms", "Power-On Delay", ftype=T_INT, default="100",
           minimum=0, maximum=60000, unit="ms"),
        _f("off_delay_ms", "Power-Off Delay", ftype=T_INT, default="200",
           minimum=0, maximum=60000, unit="ms"),
        _f("off_protection", "Power-Off Protection", ftype=T_BOOL,
           default="true"),
        # impedance / voltage / rails-up sequence
        _f("sequence", "Rail Sequence", ftype=T_TEXT, required=True,
           remarks="one 'rail:delay_s' entry per line"),
        _f("voltage_tolerance_pct", "Voltage Tolerance", ftype=T_FLOAT,
           default="0.1", minimum=0.0, maximum=5.0, unit="%"),
        _f("impedance_min_ohm", "Impedance Min", ftype=T_FLOAT,
           default="1.5", minimum=0.0, unit="Ohm"),
        _f("sample_rate_hz", "Sample Rate", ftype=T_INT, default="1000",
           minimum=1, maximum=250000, unit="Hz"),
        _f("pre_trigger_s", "Pre-Trigger", ftype=T_FLOAT, default="-0.5",
           unit="s"),
        _f("post_trigger_s", "Post-Trigger", ftype=T_FLOAT, default="6.0",
           unit="s"),
        _f("anomaly_policy", "Anomaly Policy", ftype=T_CHOICE,
           choices=("stop", "warn"), default="stop"),
    ),
    "clocks": (
        _f("clocks", "Clock Definitions", ftype=T_TEXT, required=True,
           remarks="one 'name:freq_hz:tolerance_pct' per line"),
        _f("stabilize_ms", "Stabilize Time", ftype=T_INT, default="100",
           minimum=0, maximum=10000, unit="ms"),
        _f("drift_check", "Drift Detection", ftype=T_BOOL,
           default="true"),
        _f("multi_domain_check", "Multi-Clock-Domain Check",
           ftype=T_BOOL, default="false"),
    ),
    "gpios": (
        _f("groups", "Pin Groups", ftype=T_TEXT, required=True,
           remarks="one 'name:pin:mode:pull' per line"),
        _f("level_threshold_v", "Level Threshold", ftype=T_FLOAT,
           default="1.5", minimum=0.0, maximum=5.0, unit="V"),
        _f("exception_check", "Exception Check Rules", ftype=T_BOOL,
           default="true"),
    ),
    # NOTE: the retired programmer / peripherals / validate_sequence /
    # preview_export modules (2026-10-13 simplification) have NO field
    # schema here any more - old YAML files carrying them are dropped
    # silently by the model migration (stages.REMOVED_MODULES).
    "fct_build": (
        # B5: the FCT Test Work Flow Sequence block is edited through
        # the FCTTestConfigPanel (Console / Wi-Fi / Bluetooth tabs);
        # the legacy generic fields become hidden bookkeeping
        _f("flow_steps", "FCT Flow", ftype=T_TEXT,
           remarks="one flow step per line", hidden=True),
        _f("yield_threshold_pct", "Yield Threshold", ftype=T_FLOAT,
           default="98.0", minimum=0.0, maximum=100.0, unit="%",
           hidden=True),
        _f("exception_branch", "Exception Branch", ftype=T_CHOICE,
           choices=("continue", "stop"), default="stop", hidden=True),
        _f("case_link", "Case Link", hidden=True),
        _f("fct_steps_yaml", "FCT Steps", ftype=T_TEXT,
           hidden=True, remarks="M50 fct.steps schema - every step inline "
                                "plus ref / override into equipment:"),
        # pre-M50 project files only (imported best effort, never re-saved)
        _f("fct_test_config_yaml", "FCT Test Config", ftype=T_TEXT,
           hidden=True, remarks="legacy fct_test_config node (pre-M50)"),
        _f("fct_sequence_cases_yaml", "FCT Sequence Steps", ftype=T_TEXT,
           hidden=True,
           remarks="legacy standard op / flash / Delay steps (pre-M50)"),
    ),
}


def fields_for(module_key: str) -> tuple[FieldSpec, ...]:
    """Return the field schema of one module.

    Args:
        module_key: Stage key (see stages.STAGE_KEYS).

    Returns:
        Tuple of :class:`FieldSpec`; empty for unknown keys.
    """
    return MODULE_FIELDS.get(module_key, ())


def module_title(module_key: str) -> str:
    """Return the UI title of one module.

    Args:
        module_key: Stage key.

    Returns:
        The stage title, or the key itself when unknown.
    """
    stage = STAGE_BY_KEY.get(module_key)
    return stage.title if stage else module_key
