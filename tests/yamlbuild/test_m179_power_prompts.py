# -*- coding: utf-8 -*-
"""M179 B: one prompt per flow, the PSU only when node 04 owns it."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild import power_paths  # noqa: E402
from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    DEFAULT_PROMPT_FCT_ON,
    SOURCE_ADAPTER,
    SOURCE_PSU,
    EquipmentConfig,
    parse_equipment_config,
)
from mtkgui.gui.yamlbuild.fct_sequence_v2_panel import (  # noqa: E402
    BuildFctSequencePanel,
)
from mtkgui.gui.yamlbuild.ict_sequence_v2 import (  # noqa: E402
    KIND_MESSAGE_GO_STOP,
    KIND_OP,
    OP_POWER,
    POWER_OFF,
    POWER_ON,
    IctStep,
    generate_sequence,
    validate_sequence,
)

POWER_NETS = ["VDD_3V3", "VDD_1V8"]
CLOCK_NETS = ["CLK_32K"]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _config(source: str = SOURCE_PSU) -> EquipmentConfig:
    config = EquipmentConfig()
    config.source = source
    config.prompt_on = "Apply 5 V on J45.1\nPress Go once the LED is on"
    config.prompt_fct_on = "Apply the DUT supply\nPress Go"
    config.prompt_off = "Remove the DC supply\nPack the DUT"
    return config


def _names(steps) -> list[str]:
    return [step.name for step in steps]


def _power_steps(steps):
    return [s for s in steps if s.kind == KIND_OP and s.op_type == OP_POWER]


# --------------------------------------------------------------- prompts
def test_prompt_lines_split_on_newlines_and_drop_blanks():
    assert power_paths.prompt_lines(" one \n\n two \n  \nthree") == \
        ["one", "two", "three"]
    assert power_paths.prompt_lines(None) == []
    assert power_paths.prompt_lines("   ") == []


def test_ict_power_reads_the_three_fields_and_the_source():
    config = _config(SOURCE_PSU)
    assert power_paths.ict_power(config) == {
        "on": ["Apply 5 V on J45.1", "Press Go once the LED is on"],
        "off": ["Remove the DC supply", "Pack the DUT"],
        "psu": True,
    }
    config.source = SOURCE_ADAPTER
    assert power_paths.ict_power(config)["psu"] is False


# ------------------------------------------------------------------- ICT
def test_ict_psu_prompts_then_powers_on_then_off_before_reset():
    config = _config(SOURCE_PSU)
    steps = generate_sequence(POWER_NETS, CLOCK_NETS, rails_enabled=False,
                              power=power_paths.ict_power(config))
    names = _names(steps)
    assert names[:2] == ["Init Instruments", "Fixture Ready"]
    assert names.index("MessageGoStop: Apply 5 V on J45.1") < \
        names.index("MessageGoStop: Press Go once the LED is on") < \
        names.index("Power On DUT")
    assert names.index("Power On DUT") < \
        names.index("Power Voltage - VDD_3V3")
    assert names[-2:] == ["Power Off DUT", "Reset Instruments"]
    # the power-off prompts are not used while MTK owns the supply
    assert not any(name.startswith("MessageGoStop: Remove")
                   for name in names)
    assert [s.power_state for s in _power_steps(steps)] == \
        [POWER_ON, POWER_OFF]
    assert validate_sequence(steps, psu=True) == (True, "")
    # the rails capture window still wraps the whole power block
    rails = generate_sequence(POWER_NETS, CLOCK_NETS, rails_enabled=True,
                              power=power_paths.ict_power(config))
    rail_names = _names(rails)
    assert rail_names.index("DAQ AI Start") < \
        rail_names.index("MessageGoStop: Apply 5 V on J45.1")
    assert rail_names.index("Power Voltage - VDD_3V3") < \
        rail_names.index("DAQ AI End")
    assert validate_sequence(rails, psu=True) == (True, "")


def test_ict_adapter_has_no_power_step_and_prompts_off():
    config = _config(SOURCE_ADAPTER)
    steps = generate_sequence(POWER_NETS, CLOCK_NETS, rails_enabled=False,
                              power=power_paths.ict_power(config))
    names = _names(steps)
    assert not _power_steps(steps)
    assert names.index("MessageGoStop: Apply 5 V on J45.1") < \
        names.index("Power Voltage - VDD_3V3")
    assert names[-3:] == ["MessageGoStop: Remove the DC supply",
                          "MessageGoStop: Pack the DUT",
                          "Reset Instruments"]
    assert validate_sequence(steps, psu=False) == (True, "")


def test_validate_accepts_adapter_without_a_power_step():
    steps = [
        IctStep(name="Init Instruments", kind=KIND_OP, op_type="instruments"),
        IctStep(name="R-GND - VDD_3V3", kind="R-GND", net="VDD_3V3"),
        IctStep(name="MessageGoStop: apply", kind=KIND_MESSAGE_GO_STOP),
        IctStep(name="Power Voltage - VDD_3V3", kind="Power Voltage",
                net="VDD_3V3"),
        IctStep(name="Reset Instruments", kind=KIND_OP, op_type="reset"),
    ]
    assert validate_sequence(steps, psu=False) == (True, "")
    # a PSU run without its power steps is still rejected
    ok, message = validate_sequence(steps, psu=True)
    assert ok is False and "power-on" in message


def test_validate_still_rejects_two_power_ons_in_psu_mode():
    steps = generate_sequence(POWER_NETS, CLOCK_NETS, rails_enabled=False)
    steps.insert(3, IctStep(name="Power On DUT (again)", kind=KIND_OP,
                            op_type=OP_POWER, power_state=POWER_ON))
    ok, message = validate_sequence(steps, psu=True)
    assert ok is False and "one power-on" in message


# ------------------------------------------------------------------- FCT
def test_fct_head_and_tail_for_psu():
    config = _config(SOURCE_PSU)
    head = power_paths.fct_head_steps(config)
    tail = power_paths.fct_tail_steps(config)
    assert _names(head) == ["MessageGoStop: Apply the DUT supply",
                            "MessageGoStop: Press Go", "Power On DUT"]
    assert _names(tail) == ["Power Off DUT"]
    for step in [*head, *tail]:
        assert (step.params or {}).get("power_source") == "node04"
        # no instrument is named by the FCT power steps
        assert "N5747A" not in step.name
        assert "DAQ" not in step.name


def test_fct_head_and_tail_for_adapter():
    config = _config(SOURCE_ADAPTER)
    head = power_paths.fct_head_steps(config)
    tail = power_paths.fct_tail_steps(config)
    assert _names(head) == ["MessageGoStop: Apply the DUT supply",
                            "MessageGoStop: Press Go"]
    assert _names(tail) == ["MessageGoStop: Remove the DC supply",
                            "MessageGoStop: Pack the DUT"]
    assert all("Power On DUT" not in name and "Power Off DUT" not in name
               for name in _names(head) + _names(tail))


def test_node06_recomputes_when_the_source_changes(qapp):
    panel = BuildFctSequencePanel()
    try:
        panel.insert_power_steps(
            power_paths.fct_head_steps(_config(SOURCE_PSU)),
            power_paths.fct_tail_steps(_config(SOURCE_PSU)))
        first = _names(panel.sequence().steps)
        assert first.count("Power On DUT") == 1
        assert first.count("Power Off DUT") == 1
        # re-entering with the adapter drops the previous node04 rows
        panel.insert_power_steps(
            power_paths.fct_head_steps(_config(SOURCE_ADAPTER)),
            power_paths.fct_tail_steps(_config(SOURCE_ADAPTER)))
        second = _names(panel.sequence().steps)
        assert "Power On DUT" not in second
        assert "Power Off DUT" not in second
        assert second.count("MessageGoStop: Remove the DC supply") == 1
        # entering again with the same source stays idempotent
        panel.insert_power_steps(
            power_paths.fct_head_steps(_config(SOURCE_ADAPTER)),
            power_paths.fct_tail_steps(_config(SOURCE_ADAPTER)))
        assert _names(panel.sequence().steps) == second
    finally:
        panel.deleteLater()


# ------------------------------------------------------------ old YAML
def test_reading_a_yaml_without_fct_on_uses_the_default():
    config = parse_equipment_config({
        "power_on_off": {
            "source": SOURCE_ADAPTER,
            "prompts": {"on": "Apply", "off": "Remove"},
        },
    })
    assert config.prompt_fct_on == DEFAULT_PROMPT_FCT_ON
    assert config.prompt_on == "Apply"
    assert config.prompt_off == "Remove"
