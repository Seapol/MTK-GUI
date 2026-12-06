# -*- coding: utf-8 -*-
"""M186 C: the project YAML console section stores channel names only;
ports / credentials resolve through the station file by name, and legacy
param-bearing entries still load unchanged."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui import project_config  # noqa: E402
from mtkgui.widgets.multi_console import MultiConsoleWidget  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def mc(qapp):
    w = MultiConsoleWidget()
    yield w
    w.deleteLater()


def test_project_yaml_console_has_names_and_no_ports(qapp):
    from mtkgui.test_workflow_page import TestWorkFlowPage
    page = TestWorkFlowPage()
    equipment = type("E", (), {"configs": {}})()
    try:
        config = project_config.build_config(page, equipment)
        console = config["console"]
        assert console
        for entry in console:
            assert set(entry) == {"name", "kind"}
            assert "params" not in entry
        blob = str(console)
        assert "COM" not in blob
        assert "password" not in blob
    finally:
        page.deleteLater()


def test_legacy_console_port_is_ignored(mc):
    """M193: a legacy params.port never becomes station state."""
    keys = mc.apply_yaml_channels(
        [{"kind": "serial", "params": {"port": "COM3"}}])
    assert keys
    assert "port" not in mc.channels[keys[0]]["params"]
    assert mc.channels[keys[0]]["runtime_port"] == ""


def test_station_channel_port_is_runtime_only(mc):
    station = [{"name": "SER1", "kind": "serial",
                "params": {"port": "COM7"}}]
    keys = mc.apply_yaml_channels(
        [{"name": "SER1", "kind": "serial"}], station_channels=station)
    assert keys
    assert "port" not in mc.channels["ser1"]["params"]
    assert mc.channels["ser1"]["runtime_port"] == ""


def test_missing_station_channel_keeps_defaults_and_warns(mc):
    warns: list[str] = []
    mc.console_log.connect(lambda line: warns.append(line))
    station = [{"name": "SER1", "kind": "serial",
                "params": {"port": "COM7"}}]
    keys = mc.apply_yaml_channels(
        [{"name": "SER9", "kind": "serial"}], station_channels=station)
    # F1: the station owns five fixed tabs; a sixth channel is not
    # created, and the YAML reference is reported as missing
    assert keys == []
    assert not any(ch["params"].get("port") for ch in mc.channels.values()
                   if ch["kind"] == "serial")
    assert any("console.missing.SER9" in line for line in warns)
