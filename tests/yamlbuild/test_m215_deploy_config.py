# -*- coding: utf-8 -*-
"""M215: node 06 shows the derived Deploy row and warns on a broken
serial-deploy configuration."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

from mtkgui.gui.yamlbuild.fct_build import deploy_config_state
from mtkgui.gui.yamlbuild.fct_sequence_v2_panel import BuildFctSequencePanel
from mtkgui.yaml_build_page import YamlBuildPage


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


LEGACY = """fct_test_config:
  dut_type: linux
  console:
    ssh_username: root
    serial_deploy: true
    serial_deploy_files:
    - local: assets_FRDM-IMX93/drivers/load_rf_drivers.sh
      remote: /root/fct_assets/drivers/load_rf_drivers.sh
"""


def test_state_from_legacy_string():
    enabled, files = deploy_config_state({"fct_test_config_yaml": LEGACY})
    assert enabled is True
    assert files[0]["remote"].startswith("/root/fct_assets")


def test_state_from_legacy_line_list():
    enabled, files = deploy_config_state(
        {"fct_test_config_yaml": LEGACY.splitlines()})
    assert enabled is True
    assert len(files) == 1


def test_state_from_new_runtime_block():
    text = """
fct:
  dut_type: linux
  runtime:
    console:
      serial_deploy: true
      serial_deploy_files:
      - local: a.sh
        remote: /root/a.sh
  steps: []
"""
    enabled, files = deploy_config_state({"fct_steps_yaml": text})
    assert enabled is True
    assert files == [{"local": "a.sh", "remote": "/root/a.sh"}]


def test_empty_config():
    assert deploy_config_state({}) == (False, [])


def test_panel_banner_for_empty_file_list(qapp):
    panel = BuildFctSequencePanel()
    panel.set_deploy_config(False, [])
    assert panel.lbl_deploy_warn.isHidden()
    panel.set_deploy_config(True, [])
    assert not panel.lbl_deploy_warn.isHidden()
    assert "file list is empty" in panel.lbl_deploy_warn.text()
    panel.set_deploy_config(True, [{"local": "a.sh",
                                    "remote": "/root/a.sh"}])
    assert panel.lbl_deploy_warn.isHidden()


def test_panel_banner_for_incomplete_entry(qapp):
    panel = BuildFctSequencePanel()
    panel.set_deploy_config(True, [{"local": "a.sh", "remote": ""}])
    assert not panel.lbl_deploy_warn.isHidden()
    assert "without a Local or Remote path" in panel.lbl_deploy_warn.text()


LEGACY_SMALL = """fct_test_config:
  dut_type: linux
  console:
    ssh_username: root
    serial_deploy: true
    serial_deploy_files:
    - local: a.sh
      remote: /root/fct_assets/a.sh
    test_commands:
    - kind: wait
      name: Boot wait for prompt
      channel: ser1
      send_enabled: false
      expect_pass: 'login:'
    - kind: send
      name: Acquire root shell
      channel: ser1
      send: root
      expect_pass: '#'
    - kind: send
      name: Prepare asset dir
      channel: ser1
      send: mkdir -p /root/fct_assets
    - kind: send
      name: Load RF drivers
      channel: ser1
      send: sh /root/fct_assets/a.sh
"""


def test_release_line_list_still_derives_the_deploy_row(qapp):
    page = YamlBuildPage()
    cases, errors = page._emit_fct_sequence_legacy(
        {"fct_test_config_yaml": LEGACY_SMALL.splitlines()})
    assert errors == []
    names = [case["name"] for case in cases]
    assert names == ["Boot wait for prompt", "Acquire root shell",
                     "Prepare asset dir", "Deploy test assets to DUT",
                     "Load RF drivers"]
    deploy = [case for case in cases if case["name"].startswith("Deploy")]
    assert len(deploy) == 1
    assert deploy[0]["kind"] == "SerialPush"


# ------------------------------------------------- power-source prompts
def test_psu_bench_drops_the_stale_adapter_fct_prompt():
    """M215: the 41-row FRDM plan must stay 41 after a plan-only apply.

    ``fct_on`` is absent from the source project; the old parser filled
    the adapter default even for ``source: psu`` and node 06 then added
    a spurious ``MessageGoStop`` row.
    """
    from mtkgui.gui.yamlbuild.station_resource import parse_station_resource

    config = parse_station_resource(
        {"power_on_off": {"source": "psu", "prompts": {}}})
    assert config.prompt_fct_on == ""


def test_psu_bench_drops_a_stored_adapter_default_but_keeps_custom_text():
    from mtkgui.gui.yamlbuild.station_resource import (
        DEFAULT_PROMPT_FCT_ON,
        parse_station_resource,
    )

    stale = parse_station_resource({"power_on_off": {
        "source": "psu", "prompts": {"fct_on": DEFAULT_PROMPT_FCT_ON}}})
    assert stale.prompt_fct_on == ""
    custom = parse_station_resource({"power_on_off": {
        "source": "psu", "prompts": {"fct_on": "Check the fixture, then Go."}}})
    assert custom.prompt_fct_on == "Check the fixture, then Go."


def test_adapter_bench_keeps_the_default_fct_prompt():
    from mtkgui.gui.yamlbuild.station_resource import (
        DEFAULT_PROMPT_FCT_ON,
        parse_station_resource,
    )

    config = parse_station_resource(
        {"power_on_off": {"source": "adapter", "prompts": {}}})
    assert config.prompt_fct_on == DEFAULT_PROMPT_FCT_ON


def test_steps_schema_emits_one_deploy_row_at_the_right_slot(qapp):
    """M215: the prefix slicing must not duplicate the derived row."""
    import yaml

    steps = [
        {"type": "Console_serial", "name": "Boot wait for prompt",
         "channel": "ser1", "send": "", "send_enabled": False,
         "wait_enabled": True, "wait_pattern": "login:", "timeout": 5.0},
        {"type": "Console_serial", "name": "Acquire root shell",
         "channel": "ser1", "send": "root", "send_enabled": True,
         "timeout": 5.0},
        {"type": "Console_serial", "name": "Prepare asset dir",
         "channel": "ser1", "send": "mkdir -p /root/fct_assets",
         "send_enabled": True, "timeout": 5.0},
        {"type": "Console_serial", "name": "Load RF drivers",
         "channel": "ser1", "send": "sh /root/fct_assets/a.sh",
         "send_enabled": True, "timeout": 5.0},
    ]
    node = {"fct": {
        "dut_type": "linux",
        "runtime": {"console": {
            "serial_deploy": True,
            "serial_deploy_files": [
                {"local": "a.sh",
                 "remote": "/root/fct_assets/a.sh"}]}},
        "steps": steps}}
    page = YamlBuildPage()
    page.model.set_fct_test_cases([])
    cases, errors = page._emit_fct_sequence(
        {"fct_steps_yaml": yaml.safe_dump(node, sort_keys=False)})
    assert errors == []
    names = [case["name"] for case in cases]
    assert names.count("Deploy test assets to DUT") == 1
    deploy = names.index("Deploy test assets to DUT")
    assert names[deploy - 1] == "Prepare asset dir"
    assert names[deploy + 1] == "Load RF drivers"
