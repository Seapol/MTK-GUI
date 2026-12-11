# -*- coding: utf-8 -*-
"""M215: the Deploy row is derived from console.serial_deploy.

The old rule anchored on a row whose name contained ``login``.  The
FRDM-IMX93 plan calls that row "Acquire root shell", so the push was
silently dropped and a plan-only run never copied its assets.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mtkgui.engine.fct_test_config import (
    ConsoleCommand,
    FctTestConfig,
    build_fct_steps,
)

FILES = [
    {"local": "assets_FRDM-IMX93/drivers/load_rf_drivers.sh",
     "remote": "/root/fct_assets/drivers/load_rf_drivers.sh"},
    {"local": "assets_FRDM-IMX93/frdm_imx93_board_test.zip",
     "remote": "/root/fct_assets/frdm_imx93_board_test.zip"},
]


def _cfg(files=None, enabled=True) -> FctTestConfig:
    cfg = FctTestConfig(dut_type="linux")
    cfg.console.ssh_username = "root"
    cfg.console.serial_deploy = enabled
    cfg.console.serial_deploy_files = list(files if files is not None
                                           else FILES)
    cfg.console.test_commands = [
        ConsoleCommand(kind="wait", name="Boot wait for prompt",
                       channel="ser1", send_enabled=False,
                       expect_pass="login:"),
        ConsoleCommand(kind="send", name="Acquire root shell",
                       channel="ser1", send="root",
                       expect_pass="#"),
        ConsoleCommand(kind="send", name="Kernel check", channel="ser1",
                       send="uname -a"),
        ConsoleCommand(kind="send", name="Prepare asset dir",
                       channel="ser1",
                       send="mkdir -p /root/fct_assets"),
        ConsoleCommand(kind="send", name="Load RF drivers", channel="ser1",
                       send="sh /root/fct_assets/load.sh"),
    ]
    return cfg


def _names(steps) -> list:
    return [step.name for step in steps]


def test_deploy_follows_the_target_directory_row():
    steps = build_fct_steps(_cfg())
    names = _names(steps)
    assert names == [
        "Boot wait for prompt",
        "Acquire root shell",
        "Kernel check",
        "Prepare asset dir",
        "Deploy test assets to DUT",
        "Load RF drivers",
    ]
    deploy = steps[4]
    assert deploy.type == "serial_put"
    assert deploy.params["fct_serial_push"]["files"] == FILES
    assert deploy.params["deploy_source"] == "config"


def test_deploy_falls_back_to_after_the_login_prologue():
    cfg = _cfg()
    cfg.console.test_commands = [
        ConsoleCommand(kind="wait", name="Boot wait for prompt",
                       channel="ser1", send_enabled=False,
                       expect_pass="login:"),
        ConsoleCommand(kind="send", name="Acquire root shell",
                       channel="ser1", send="root"),
        ConsoleCommand(kind="send", name="Kernel check", channel="ser1",
                       send="uname -a"),
    ]
    names = _names(build_fct_steps(cfg))
    assert names == ["Boot wait for prompt", "Acquire root shell",
                     "Deploy test assets to DUT", "Kernel check"]


def test_no_deploy_without_files():
    assert "Deploy test assets to DUT" not in _names(
        build_fct_steps(_cfg(files=[])))


def test_no_deploy_when_switch_is_off():
    assert "Deploy test assets to DUT" not in _names(
        build_fct_steps(_cfg(enabled=False)))
