# -*- coding: utf-8 -*-
"""M175 C2: the primary-slot declaration survives the YAML round-trip.

M179 removed node 04's input card (the declaration no longer styles a
row); the field stays on the equipment node so an old project loads and
re-emits it unchanged.
"""
from __future__ import annotations

from mtkgui.gui.yamlbuild.equipment_config import (
    EquipmentConfig,
    PowerInputWay,
    emit_equipment_config,
    parse_equipment_config,
)


def test_export_and_load_carry_the_primary_slot():
    config = EquipmentConfig()
    config.power_inputs = [PowerInputWay(
        key="way1", net="DC_5V_IN", label="Primary Input 1",
        primary_slot=1, confirmed=True, tier=0)]
    doc = emit_equipment_config(config)
    entry = doc["power_inputs"][0]
    assert entry["primary_slot"] == 1
    loaded = parse_equipment_config(doc)
    assert loaded.power_inputs[0].primary_slot == 1
    assert loaded.power_inputs[0].label == "Primary Input 1"
