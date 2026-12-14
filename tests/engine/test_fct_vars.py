# -*- coding: utf-8 -*-
"""M200: static FCT run variables from the Equipment / YAML snapshot."""
from __future__ import annotations

import os

from mtkgui.engine.fct_exec import (
    FctContext,
    execute_fct_step,
    _render_step_variables,
)
from mtkgui.engine.fct_vars import (
    build_static_variables,
    referenced_variables,
    render_variables,
    variable_rows,
)
from mtkgui.gui.yamlbuild.fct_build import FctStep
from mtkgui.gui.yamlbuild.fct_sequence_v2_panel import _step_variable_refs


def _equipment():
    return {
        "host_pc": {
            "groups": {
                "rj45": {"host_ip": "10.10.0.2"},
                "wifi": {"host_ip": "172.20.0.2",
                         "hotspot_ssid": "HOST-HOTSPOT",
                         "hotspot_password": "host-pass"},
                "bluetooth": {
                    "host_name": "HOST-PC",
                    "host_address": "AA:BB:CC:DD:EE:FF",
                    "dut_name": "FRDM-DUT",
                    "dut_address": "11:22:33:44:55:66",
                },
            },
        },
        "router": {
            "groups": {
                "ap": {"ssid": "LINE9-AP", "password": "router-pass"},
                "ethernet": {"router_ip": "192.168.71.1"},
            },
        },
        "dut": {
            "bluetooth": {
                "name": "FRDM-DUT",
                "bd_addr": "11:22:33:44:55:66",
            },
            "wifi": {"ssid": "DUT-SOFTAP", "interface": "mlan0"},
            "ssh": {"ip": "192.168.71.50", "username": "root"},
        },
    }


def test_build_static_variables_reads_equipment_groups():
    values = build_static_variables(equipment=_equipment())
    assert values["host_wired_ip"] == "10.10.0.2"
    assert values["host_wifi_ip"] == "172.20.0.2"
    assert values["host_ip"] == "10.10.0.2"
    assert values["router_ip"] == "192.168.71.1"
    assert values["router_ap_ssid"] == "LINE9-AP"
    assert values["router_ap_password"] == "router-pass"
    assert values["ssid"] == "LINE9-AP"
    assert values["password"] == "router-pass"
    assert values["bt_name"] == "FRDM-DUT"
    assert values["dut_bt_name"] == "FRDM-DUT"
    assert values["dut_bt_addr"] == "11:22:33:44:55:66"
    assert values["host_bt_addr"] == "AA:BB:CC:DD:EE:FF"
    assert values["dut_wifi_ssid"] == "DUT-SOFTAP"
    assert values["dut_wifi_interface"] == "mlan0"
    assert values["dut_ssh_ip"] == "192.168.71.50"
    assert values["dut_ssh_user"] == "root"


def test_explicit_fct_config_wins_over_equipment():
    class Wifi:
        ap_ssid = "YAML-AP"
        ap_password = "yaml-pass"
        host_ip = "10.0.0.9"

    class Bluetooth:
        expected_name = "YAML-DUT"

    values = build_static_variables(
        equipment=_equipment(), wifi=Wifi(), bluetooth=Bluetooth())
    assert values["ssid"] == "YAML-AP"
    assert values["password"] == "yaml-pass"
    assert values["bt_name"] == "YAML-DUT"
    assert values["host_ip"] == "10.0.0.9"


def test_render_variables_is_single_pass_and_keeps_unknown():
    values = {"host_ip": "10.10.0.2", "ssid": "{{host_ip}}"}
    text = "ping {{host_ip}}; echo '{{ssid}}' {{missing}}"
    assert render_variables(text, values) == \
        "ping 10.10.0.2; echo '{{host_ip}}' {{missing}}"
    assert referenced_variables(text) == ["host_ip", "ssid", "missing"]


def test_variable_rows_marks_secrets():
    rows = {row[0]: row for row in variable_rows({"password": "x"})}
    assert rows["password"][3] is True
    assert rows["host_ip"][3] is False


def test_fct_context_renders_static_vars():
    ctx = FctContext(run_vars={"host_ip": "10.10.0.2"})
    assert ctx.render("ping {{host_ip}}") == "ping 10.10.0.2"


def test_step_variable_refs_walks_params():
    step = FctStep(name="cmd", category="Console", type="serial",
                   command="echo {{host_ip}}",
                   params={"send": "curl {{ssid}}", "nested": ["{{bt_name}}"]})
    assert _step_variable_refs(step) == ["host_ip", "ssid", "bt_name"]


def test_render_step_variables_does_not_mutate_original():
    ctx = FctContext(run_vars={"host_ip": "10.10.0.2",
                               "ssid": "LINE9-AP"})
    step = FctStep(name="cmd", category="Console", type="serial",
                   command="echo {{host_ip}}",
                   expect_pass=["OK"],
                   params={"send": "join {{ssid}}"})
    rendered = _render_step_variables(step, ctx)
    assert rendered.command == "echo 10.10.0.2"
    assert rendered.params["send"] == "join LINE9-AP"
    assert step.command == "echo {{host_ip}}"
    assert step.params["send"] == "join {{ssid}}"


class _SftpPutChannel:
    def __init__(self):
        self.put = ()

    def put_file(self, local, remote):
        self.put = (local, remote)


def test_execute_sftp_renders_run_vars_in_path():
    channel = _SftpPutChannel()
    step = FctStep(
        name="push", category="Console", type="serial", channel="ssh1",
        timeout_s=5.0,
        params={"fct_console": True, "kind": "sftp_put",
                "action": "sftp_put",
                "local": "{{host_ip}}/assets/run.sh",
                "remote": "/root/run.sh"})
    ctx = FctContext(channels={"ssh1": channel},
                     run_vars={"host_ip": "10.10.0.2"})
    outcome = execute_fct_step(step, ctx)
    assert outcome.verdict == "PASS"
    assert channel.put == (os.path.normpath("10.10.0.2/assets/run.sh"),
                           "/root/run.sh")


def test_runner_builds_run_vars_from_equipment_provider():
    from mtkgui.engine.runner import TestRunner

    class Env:
        equipment_configs_provider = staticmethod(
            lambda: _equipment())

    values = TestRunner._fct_run_vars(None, Env())
    assert values["host_ip"] == "10.10.0.2"
    assert values["host_bt_addr"] == "AA:BB:CC:DD:EE:FF"


def test_serial_ports_are_run_variables_not_yaml_values():
    values = build_static_variables(
        equipment=_equipment(),
        serial_ports={"ser1": "COM15", "ser2": {"port": "COM14"}})
    assert values["ser1_port"] == "COM15"
    assert values["ser2_port"] == "COM14"
    assert values["ser3_port"] == ""
    assert values["ser4_port"] == ""


def test_runner_reads_runtime_serial_ports_from_console():
    from mtkgui.engine.runner import TestRunner

    class Console:
        channels = {
            "ser1": {"kind": "serial", "runtime_port": "COM15"},
            "ser2": {"kind": "serial", "runtime_port": "COM14"},
            "ssh1": {"kind": "ssh", "params": {
                "host": "192.168.71.50", "username": "root"}},
        }

    class Env:
        equipment_configs_provider = staticmethod(
            lambda: _equipment())
        multi_console = Console()

    values = TestRunner._fct_run_vars(None, Env())
    assert values["ser1_port"] == "COM15"
    assert values["ser2_port"] == "COM14"
    assert values["dut_ssh_ip"] == "192.168.71.50"


def test_host_bt_addr_falls_back_to_the_adapter(monkeypatch):
    """M230: an empty Equipment field is filled from the host adapter."""
    from mtkgui.engine import host_platform

    monkeypatch.setattr(host_platform, "host_bt_identity",
                        lambda: ("HOST-PC", "2C:6D:C1:AB:93:60"))
    values = build_static_variables(equipment={})
    assert values["host_bt_addr"] == "2C:6D:C1:AB:93:60"


def test_host_bt_addr_keeps_the_token_when_undiscoverable(monkeypatch):
    """M230: no adapter must not render `l2ping ""` on the DUT."""
    from mtkgui.engine import host_platform

    monkeypatch.setattr(host_platform, "host_bt_identity", lambda: ("", ""))
    values = build_static_variables(equipment={})
    assert values["host_bt_addr"] == "{{host_bt_addr}}"
    assert render_variables("P='{{host_bt_addr}}'", values) == \
        "P='{{host_bt_addr}}'"
