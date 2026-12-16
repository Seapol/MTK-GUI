# -*- coding: utf-8 -*-
"""M212: a plan-only apply must hand back the node-04 power rows.

The Release plan carries no power rows (node 04 owns them) and the FCT
executor only power-cycles through an explicit ``power_on`` / ``power_off``
step.  ``_emit_fct_sequence`` therefore re-attaches the node-04 head/tail
rows the same way node 06 does on entry - without duplicating them when
the project already stores a full sequence.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

import yaml

from mtkgui.gui.yamlbuild.station_resource import StationResource
from mtkgui.yaml_build_page import YamlBuildPage


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def page(qapp):
    page = YamlBuildPage()
    station = StationResource()
    station.source = "psu"
    page.model.set_station_resource(station)
    return page


def _one_command_config():
    """A minimal console-only FCT config: one wait row, no RF."""
    text = {
        "fct_test_config": {
            "dut_type": "linux",
            "console": {
                "port": "COM4",
                "baudrate": 115200,
                "channel": "ser1",
                "test_commands": [
                    {"name": "Boot wait for prompt", "channel": "ser1",
                     "wait": "login:", "timeout": 30.0},
                ],
            },
        }
    }
    return yaml.safe_dump(text, sort_keys=False)


def _names(cases):
    return [c.get("name") for c in cases]


def test_plan_only_sequence_gets_power_head_and_tail(page):
    cases, errors = page._emit_fct_sequence(
        {"fct_test_config_yaml": _one_command_config()})
    assert errors == []
    assert _names(cases)[0] == "Power On DUT"
    assert _names(cases)[-1] == "Power Off DUT"


def test_power_rows_are_not_duplicated_on_reapply(page):
    first, _ = page._emit_fct_sequence(
        {"fct_test_config_yaml": _one_command_config()})
    second, _ = page._emit_fct_sequence(
        {"fct_test_config_yaml": _one_command_config()})
    assert _names(first) == _names(second)
    assert _names(second).count("Power On DUT") == 1
    assert _names(second).count("Power Off DUT") == 1


def test_stored_sequence_wins_without_extra_power_rows(page):
    stored = [{"name": "Stored A"}, {"name": "Stored B"}]
    page.model.set_fct_test_cases(stored)
    cases, errors = page._emit_fct_sequence({})
    assert errors == []
    assert _names(cases) == ["Stored A", "Stored B"]


def test_adapter_source_keeps_prompt_rows_only(qapp):
    page = YamlBuildPage()
    station = StationResource()
    station.source = "adapter"
    station.prompt_fct_on = "Apply the DUT main supply."
    page.model.set_station_resource(station)
    cases, errors = page._emit_fct_sequence(
        {"fct_test_config_yaml": _one_command_config()})
    assert errors == []
    names = _names(cases)
    # adapter = the operator applies power: prompts, no PSU ops
    assert "Power On DUT" not in names
    assert "Power Off DUT" not in names
    assert any(str(n).startswith("MessageGoStop:") for n in names)


def test_release_fct_plan_keeps_single_power_on_and_off(page):
    release = (Path(__file__).resolve().parents[2]
               / "examples" / "fct_frdm_imx93"
               / "FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml")
    doc = yaml.safe_load(release.read_text(encoding="utf-8"))
    params = doc["yaml_build"]["modules"]["fct_build"]
    cases, errors = page._emit_fct_sequence(params)
    assert errors == []
    names = _names(cases)
    assert len(cases) == 43
    assert names[0] == "Power On DUT"
    assert names[-1] == "Power Off DUT"
    assert names.count("Power On DUT") == 1
    assert names.count("Power Off DUT") == 1


def test_ict_only_model_stays_empty(qapp):
    page = YamlBuildPage()
    station = StationResource()
    station.source = "psu"
    page.model.set_station_resource(station)
    cases, errors = page._emit_fct_sequence({})
    assert errors == []
    assert cases == []
