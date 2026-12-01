# -*- coding: utf-8 -*-
"""M184: the operator prompt follows the power source.

A PSU source is deterministic (the N5747A powers the DUT on and off), so
it carries no adapter GoStop text.  Only an adapter source shows the
power-up / power-off prompts.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild import power_paths  # noqa: E402
from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    DEFAULT_PROMPT_FCT_ON,
    DEFAULT_PROMPT_OFF,
    DEFAULT_PROMPT_ON,
    SOURCE_ADAPTER,
    EquipmentConfig,
    validate,
)
from mtkgui.gui.yamlbuild.ict_sequence_v2 import generate_sequence  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _names(steps) -> list[str]:
    return [s.name for s in steps]


def test_psu_default_has_no_prompt_and_one_power_on():
    config = EquipmentConfig()          # source defaults to SOURCE_PSU
    power = power_paths.ict_power(config)
    assert power["psu"] is True
    assert power["on"] == []
    assert power["off"] == []
    names = _names(generate_sequence(
        ["VDD"], ["CLK"], rails_enabled=False, power=power))
    assert not any(name.startswith("MessageGoStop") for name in names)
    assert names.count("Power On DUT") == 1
    assert names.count("Power Off DUT") == 1


def test_adapter_default_has_two_prompts_and_no_power_row():
    config = EquipmentConfig(source=SOURCE_ADAPTER)
    power = power_paths.ict_power(config)
    assert power["psu"] is False
    assert power["on"] == [DEFAULT_PROMPT_ON]
    assert power["off"] == [DEFAULT_PROMPT_OFF]
    names = _names(generate_sequence(
        ["VDD"], ["CLK"], rails_enabled=False, power=power))
    assert names.count("Power On DUT") == 0
    assert names.count("Power Off DUT") == 0
    assert names.count(f"MessageGoStop: {DEFAULT_PROMPT_ON}") == 1
    assert names.count(f"MessageGoStop: {DEFAULT_PROMPT_OFF}") == 1


def test_fct_head_tail_follow_the_source():
    psu = EquipmentConfig()
    assert _names(power_paths.fct_head_steps(psu)) == ["Power On DUT"]
    assert _names(power_paths.fct_tail_steps(psu)) == ["Power Off DUT"]

    adapter = EquipmentConfig(source=SOURCE_ADAPTER)
    assert _names(power_paths.fct_head_steps(adapter)) == [
        f"MessageGoStop: {DEFAULT_PROMPT_FCT_ON}"]
    assert _names(power_paths.fct_tail_steps(adapter)) == [
        f"MessageGoStop: {DEFAULT_PROMPT_OFF}"]
    assert "Power On DUT" not in _names(power_paths.fct_head_steps(adapter))
    assert "Power Off DUT" not in _names(power_paths.fct_tail_steps(adapter))


def test_switch_on_node04_swaps_untouched_defaults_only(qapp):
    from mtkgui.gui.yamlbuild.equipment_panel import EquipmentConfigPanel
    panel = EquipmentConfigPanel()
    try:
        # PSU is the default source -> empty prompts
        assert panel.prompt_on.toPlainText() == ""
        assert panel.prompt_fct_on.toPlainText() == ""
        assert panel.prompt_off.toPlainText() == ""
        # switch to adapter -> untouched defaults become the adapter text
        panel.src_adapter.setChecked(True)
        assert panel.prompt_on.toPlainText() == DEFAULT_PROMPT_ON
        assert panel.prompt_fct_on.toPlainText() == DEFAULT_PROMPT_FCT_ON
        assert panel.prompt_off.toPlainText() == DEFAULT_PROMPT_OFF
        # operator-typed text is preserved across a switch back to PSU
        panel.prompt_on.setPlainText("Keep me")
        panel.src_psu.setChecked(True)
        assert panel.prompt_on.toPlainText() == "Keep me"
        assert panel.prompt_fct_on.toPlainText() == ""
        assert panel.prompt_off.toPlainText() == ""
    finally:
        panel.deleteLater()


def test_validate_refuses_the_adapter_prompt_under_psu():
    config = EquipmentConfig()
    config.check_run = True
    config.prompt_on = DEFAULT_PROMPT_ON
    ok, item = validate(config)
    assert not ok
    assert item == ("ICT power-up prompt mentions the adapter "
                    "but the N5747A owns the power")


def test_validate_refuses_an_adapter_with_no_prompt():
    config = EquipmentConfig(source=SOURCE_ADAPTER)
    config.check_run = True
    config.prompt_on = ""
    ok, item = validate(config)
    assert not ok
    assert item == "adapter source needs a power-up prompt"
