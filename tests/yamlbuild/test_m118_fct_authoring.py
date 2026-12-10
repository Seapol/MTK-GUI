# -*- coding: utf-8 -*-
"""M83: node 06 authoring defaults — a new row is executable.

The panel used to add an empty shell step; the executor then routed
nothing (no ``fct_console`` / ``action`` / ``fct_rf`` / ``style``).  These
tests pin the minimum executable skeleton and the operator guard rails.
"""
from __future__ import annotations

import json

from mtkgui.engine.step_types import (
    CATEGORY_CONSOLE,
    CATEGORY_EXTERNAL_GUI,
    CATEGORY_MESSAGE,
    CATEGORY_OPERATION,
    CATEGORY_TRANSFER,
    CATEGORY_WIFI,
)
from mtkgui.gui.yamlbuild.fct_build import (
    build_fct_sequence,
    default_fct_step,
    to_project_fct_cases,
)


def _panel(_qapp_session):
    from mtkgui.gui.yamlbuild.fct_sequence_v2_panel import (
        BuildFctSequencePanel,
    )

    panel = BuildFctSequencePanel()
    panel.set_console_channels([{"key": "ser1"}, {"key": "ssh1"}])
    panel.set_sequence(build_fct_sequence("authoring"))
    return panel


def _add(panel, category, sub_type):
    panel._add_step(category, sub_type)
    index = len(panel.sequence().steps) - 1
    panel.table.setCurrentCell(index, 0)
    return index


def _step(panel, index):
    return panel.sequence().steps[index]


def test_console_serial_default_is_executable(_qapp_session):
    panel = _panel(_qapp_session)
    index = _add(panel, CATEGORY_CONSOLE, "serial")
    step = _step(panel, index)
    assert step.channel == "ser1"          # first configured channel
    assert step.params["fct_console"] is True
    assert step.params["kind"] == "console"
    # M201: a fresh row has no active stage until the operator enables
    # one; the panel refuses to save an empty row.
    assert step.params["send_enabled"] is False
    assert step.params["capture_enabled"] is False

    panel.edit_wait_enabled.setChecked(True)
    panel.edit_wait.setText("login:")
    panel.edit_send_enabled.setChecked(True)
    panel.edit_send.setText("uname -r")
    panel.edit_capture_enabled.setChecked(True)
    panel.edit_capture_pass.setPlainText("Linux")
    panel.edit_capture_fail.setPlainText("ERROR")
    step = _step(panel, index)
    assert step.expect_pass == ["Linux"]
    assert step.expect_fail == ["ERROR"]
    assert step.params["wait_pattern"] == "login:"
    assert step.params["expect_pass_re"] == "Linux"
    assert step.params["expect_fail_re"] == "ERROR"
    assert panel.validate() == (True, "")

    marker = to_project_fct_cases(panel.sequence())[index]
    assert marker["op_params"]["fct_step"]["params"]["fct_console"] is True
    assert marker["op_params"]["fct_step"]["channel"] == "ser1"


def test_console_requires_channel_and_judge(_qapp_session):
    panel = _panel(_qapp_session)
    panel.set_console_channels([])         # standalone / none configured
    index = _add(panel, CATEGORY_CONSOLE, "serial")
    panel.edit_wait.setText("login:")
    ok, text = panel.validate()
    assert not ok
    assert "channel" in text

    panel.edit_channel.setCurrentText("ser1")
    panel.edit_wait_enabled.setChecked(True)
    panel.edit_capture_enabled.setChecked(True)
    panel.edit_capture_pass.setPlainText("Linux")
    assert panel.validate() == (True, "")


def test_console_not_tested_is_an_explicit_skip(_qapp_session):
    panel = _panel(_qapp_session)
    index = _add(panel, CATEGORY_CONSOLE, "serial")
    panel.edit_not_tested.setChecked(True)
    step = _step(panel, index)
    assert step.not_tested is True
    assert panel.validate() == (True, "")
    case = to_project_fct_cases(panel.sequence())[index]
    assert case["enable"] is False
    assert case["not_tested"] is True


def test_delay_default_and_write(_qapp_session):
    panel = _panel(_qapp_session)
    index = _add(panel, CATEGORY_OPERATION, "delay")
    panel.edit_delay_ms.setValue(2500)
    step = _step(panel, index)
    assert step.params["op"] == "Delay"
    assert step.params["fct_delay_ms"] == 2500


def test_transfer_default_and_paths(_qapp_session):
    panel = _panel(_qapp_session)
    index = _add(panel, CATEGORY_TRANSFER, "serial_put")
    panel.edit_local.setText("assets/a.sh")
    panel.edit_remote.setText("/root/a.sh")
    step = _step(panel, index)
    assert step.params["fct_serial_transfer"]["direction"] == "push"
    assert step.params["local"] == "assets/a.sh"
    assert step.params["remote"] == "/root/a.sh"
    assert panel.validate() == (True, "")


def test_message_and_flash_carry_routing_keys(_qapp_session):
    panel = _panel(_qapp_session)
    index = _add(panel, CATEGORY_MESSAGE, "yesno")
    panel.edit_message.setText("Do the thing?")
    step = _step(panel, index)
    assert step.params["style"] == "yesno"
    assert step.params["message"] == "Do the thing?"

    flash_index = _add(panel, CATEGORY_EXTERNAL_GUI, "flash")
    flash = _step(panel, flash_index)
    assert flash.params["slot"] == "fat"
    assert "flash_gui_path" in flash.params   # runner injects at run
    assert flash.params["style"] == "gostop"


def test_wifi_scan_default_is_routable(_qapp_session):
    panel = _panel(_qapp_session)
    index = _add(panel, CATEGORY_WIFI, "scan")
    step = _step(panel, index)
    assert step.params["tool_family"] == "wifi"
    assert step.params["fct_rf"]["mode"] == "rssi_only"


def test_duplicate_copies_params(_qapp_session):
    panel = _panel(_qapp_session)
    index = _add(panel, CATEGORY_WIFI, "scan")
    panel._duplicate_step()
    steps = panel.sequence().steps
    assert len(steps) >= index + 2
    assert steps[index + 1].params == steps[index].params
    assert steps[index + 1].name != steps[index].name


def test_default_fct_step_skeletons_are_json_serialisable():
    for category in (CATEGORY_OPERATION, CATEGORY_CONSOLE,
                     CATEGORY_MESSAGE, CATEGORY_EXTERNAL_GUI,
                     CATEGORY_TRANSFER, CATEGORY_WIFI):
        step = default_fct_step(category, _first_type(category))
        json.dumps(step.to_dict())
        if category == CATEGORY_TRANSFER:
            # A new transfer is intentionally incomplete: it has no
            # channel / paths until the operator supplies them.
            errors = " ".join(step.validate(set()))
            assert "channel" in errors and "Local" in errors
            step.channel = ("ssh1" if step.type.startswith("sftp")
                            else "ser1")
            step.params["local"] = "l"
            step.params["remote"] = "r"
            if step.type.startswith("serial"):
                step.params["fct_serial_transfer"] = {
                    "direction": ("pull" if step.type == "serial_pull"
                                  else "push"),
                    "local": "l", "remote": "r", "baud": 0,
                    "console_baud": 115200}
        assert step.validate(set()) == []


def _first_type(category):
    from mtkgui.engine.step_types import FCT_STEP_CATEGORIES

    return FCT_STEP_CATEGORIES[category][0]
