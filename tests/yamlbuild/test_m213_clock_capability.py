# -*- coding: utf-8 -*-
"""M213: node 02 classifies clocks by kind, node 04 allocates by the
capability of the rack.

The owner's ruling (2026-12-11): a single-ended clock is always an SE
Clock at node 02, whatever its frequency.  Node 04 then gives it a
channel only when an instrument can actually cover the band; a clock
above 6 MHz keeps its Clock row, takes no channel (``out of range``) and
never reaches the ICT sequence - the two levels are never inverted.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from mtkgui.gui.yamlbuild.model import YamlBuildModel
from mtkgui.gui.yamlbuild.parse_nets_v2 import (V2NetRow, collapse_route_a)
from mtkgui.gui.yamlbuild.station_resource import (
    RESOURCE_OUT_OF_RANGE,
    RESOURCE_TOTALIZER,
    ClockRow,
    StationResource,
    map_clock_resource,
    validate,
)


def test_map_clock_resource_is_capability_driven():
    assert map_clock_resource(32_768) == RESOURCE_TOTALIZER
    assert map_clock_resource(1_000_000) == "u2355a:counter"
    assert map_clock_resource(40_000_000) == RESOURCE_OUT_OF_RANGE


def test_out_of_range_clock_is_not_testable():
    """A clock carrying ``out of range`` is Do-Not-Test at node 05 - it
    is not an unconfigured row, it is an unmeasurable one."""
    model = YamlBuildModel()
    model.imported["testable_nets"] = {
        "CLK_40M": {"category": "Clock", "members": ["R923.2"]},
        "SXOSC_EXTAL": {"category": "Clock", "members": ["C820.1"]},
        "CLK_UNSET": {"category": "Clock", "members": ["TP1.1"]},
    }
    model.set_channel_allocation({"clock": [
        {"net": "CLK_40M", "se_clock_hz": RESOURCE_OUT_OF_RANGE},
        {"net": "SXOSC_EXTAL", "se_clock_hz": RESOURCE_TOTALIZER},
        {"net": "CLK_UNSET", "se_clock_hz": ""},
    ]})
    got = model.allocated_testable()
    assert set(got) == {"SXOSC_EXTAL"}


def test_station_accepts_unallocated_clock_but_not_an_inverted_one():
    station = StationResource()
    station.clock_rows = [
        ClockRow(net="CLK_40M", nominal_hz=40e6,
                 resource=RESOURCE_TOTALIZER),
    ]
    ok, error = validate(station)
    assert not ok and "does not fit" in error

    station.clock_rows[0].resource = RESOURCE_OUT_OF_RANGE
    ok, _error = validate(station)
    assert ok

    station.clock_rows[0].resource = ""
    ok, _error = validate(station)
    assert ok


def test_route_a_clock_nominal_comes_from_the_net_name():
    """The net name carries the frequency (CLK_40M, R_OSC_CLK_12P288M);
    node 04 needs it to decide whether the rack can measure the clock."""
    state = collapse_route_a(_route_a())
    clocks = {row.name: row for row in state.rows if row.category == "SE Clock"}
    assert clocks["CLK_40M"].nominal.startswith("40000")
    assert clocks["R_OSC_CLK_12P288M"].nominal.startswith("12288")


def _route_a():
    from mtkgui.ict.netparse import ParseNetsResult
    from mtkgui.ict.netparse.model import NetRecord
    return ParseNetsResult(clock=[
        NetRecord(name="CLK_40M", members=["R923.2", "U136.3"]),
        NetRecord(name="R_OSC_CLK_12P288M", members=["R442.1", "Y8.3"]),
    ])
