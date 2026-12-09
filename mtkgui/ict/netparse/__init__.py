# -*- coding: utf-8 -*-
"""Headless ICT net parsing (no Qt, no ``mtkgui.gui`` imports).

Public API::

    from mtkgui.ict.netparse import parse_nets_file, parse_testable_nets

    result = parse_nets_file("board.net")
    print(result.summary())
"""
from .model import (CATEGORIES, CATEGORY_CLOCK,
                    CATEGORY_CONTROL_IO_LABEL, CATEGORY_GND,
                    CATEGORY_GPIO, CATEGORY_OTHER, CATEGORY_OTHERS,
                    CATEGORY_POWER, CATEGORY_SE_CLOCK,
                    NET_TYPE_CLOCK_SINGLE, NET_TYPE_DIFF_PAIR,
                    NET_TYPE_GND_REF, NET_TYPE_POWER, NET_TYPE_SIGNAL,
                    NET_TYPES, SUBCLASS_SYSTEM_RANDOM,
                    SUBCLASS_UNCLASSIFIED, NetCollection, NetlistData,
                    NetRecord, ParseNetsResult)
from .route_b import (REASON_Y_DESIGNATOR, RESULTS_SHEET, RouteBCheck,
                      RouteBNet, RouteBResult, parse_results_sheet)
from .netlist import (parse_netlist, parse_netlist_file,
                      read_text_any_encoding)
from .spf import SpfData, SpfParseError, cross_check_nets, parse_spf
from .formats import (clean_net_text, detect_netlist_format,
                      parse_allegro_report, parse_netlist_auto,
                      parse_pstxnet)
from .classify import classify_clock, classify_nets
from .priority import rank_result
from .capacity import (DEFAULT_LIMITS, ResourceLimits, parse_limits,
                       truncate)
from .device_roles import (CLOCK_GEN as ROLE_CLOCK_GEN,
                           FPGA as ROLE_FPGA, INTERFACE_CHIP as ROLE_INTERFACE,
                           LOAD as ROLE_LOAD, role_for_part_number)
from .rules import (DEFAULT_RULES, EXCLUDED_REASON as RULE_EXCLUDED_REASON,
                    RULE_SLOTS, RULES_VERSION, SYSTEM_RANDOM_RE,
                    apply_user_rules, classify_net, control_io_rule,
                    exclude_pattern, validate_rules)
from .testpoints import select_test_points
from .parser import (EXCLUDED_REASON, parse_nets_file,
                     parse_testable_nets)
from .export import (RESULT_SCHEMA, result_to_csv, result_to_dict,
                     result_to_json)
from .rule_layers import (BASE_SCHEMA as RULES_BASE_SCHEMA,
                          RULES_SCHEMA as EXTERNAL_RULES_SCHEMA,
                          export_base_rules, load_external,
                          regression_gate, suggest)

__all__ = [
    "CATEGORIES", "CATEGORY_CLOCK", "CATEGORY_CONTROL_IO_LABEL",
    "CATEGORY_GND", "CATEGORY_GPIO", "CATEGORY_OTHER", "CATEGORY_OTHERS",
    "CATEGORY_POWER", "CATEGORY_SE_CLOCK",
    "NET_TYPE_CLOCK_SINGLE", "NET_TYPE_DIFF_PAIR", "NET_TYPE_GND_REF",
    "NET_TYPE_POWER", "NET_TYPE_SIGNAL", "NET_TYPES",
    "SUBCLASS_SYSTEM_RANDOM", "SUBCLASS_UNCLASSIFIED",
    "NetCollection", "NetlistData", "NetRecord", "ParseNetsResult",
    "REASON_Y_DESIGNATOR", "RESULTS_SHEET", "RouteBCheck", "RouteBNet",
    "RouteBResult", "parse_results_sheet",
    "parse_netlist", "parse_netlist_file", "read_text_any_encoding",
    "SpfData", "SpfParseError", "cross_check_nets", "parse_spf",
    "clean_net_text", "detect_netlist_format", "parse_allegro_report",
    "parse_netlist_auto", "parse_pstxnet", "classify_clock",
    "classify_nets", "rank_result", "DEFAULT_LIMITS", "ResourceLimits",
    "parse_limits", "truncate",
    "DEFAULT_RULES", "RULE_EXCLUDED_REASON",
    "RULE_SLOTS", "SYSTEM_RANDOM_RE", "apply_user_rules", "classify_net",
    "control_io_rule", "exclude_pattern", "validate_rules",
    "select_test_points",
    "EXCLUDED_REASON", "parse_nets_file", "parse_testable_nets",
    "RESULT_SCHEMA", "result_to_csv", "result_to_dict",
    "result_to_json",
    "RULES_VERSION", "RULES_BASE_SCHEMA", "EXTERNAL_RULES_SCHEMA",
    "export_base_rules", "load_external", "regression_gate", "suggest",
]
