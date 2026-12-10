# -*- coding: utf-8 -*-
"""M200: Node 06 exposes the static run-variable table read-only."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from mtkgui.engine.fct_vars import STATIC_VARIABLE_NAMES
from mtkgui.gui.yamlbuild.fct_sequence_v2_panel import (
    BuildFctSequencePanel,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _equipment():
    return {
        "host_pc": {"groups": {
            "rj45": {"host_ip": "10.10.0.2"},
            "bluetooth": {"host_address": "AA:BB:CC:DD:EE:FF"},
        }},
        "router": {"groups": {
            "ap": {"ssid": "LINE9-AP", "password": "secret"},
        }},
        "dut": {"bluetooth": {"name": "FRDM-DUT"}},
    }


def test_run_variables_table_is_read_only_and_masks_password(qapp):
    panel = BuildFctSequencePanel()
    try:
        panel.set_station_equipment(_equipment())
        names = [panel.run_vars_table.item(row, 0).text()
                 for row in range(panel.run_vars_table.rowCount())]
        assert "host_ip" in names
        assert "password" in names
        row = names.index("password")
        assert panel.run_vars_table.item(row, 1).text() == "••••••"
        assert panel.run_vars_table.editTriggers() == \
            panel.run_vars_table.EditTrigger.NoEditTriggers
    finally:
        panel.deleteLater()


def test_insert_run_variable_into_console_send(qapp):
    panel = BuildFctSequencePanel()
    try:
        panel.set_station_equipment(_equipment())
        names = [panel.run_vars_table.item(row, 0).text()
                 for row in range(panel.run_vars_table.rowCount())]
        panel.run_vars_table.setCurrentCell(names.index("host_ip"), 0)
        panel.edit_category.setCurrentText("Console")
        panel.edit_send.setText("ping ")
        panel.edit_send.setCursorPosition(len("ping "))
        panel._insert_run_variable()
        assert panel.edit_send.text() == "ping {{host_ip}}"
    finally:
        panel.deleteLater()


def test_unknown_static_variable_is_rejected(qapp):
    panel = BuildFctSequencePanel()
    try:
        panel.set_station_equipment(_equipment())
        panel.set_sequence(_sequence_with(
            "echo {{not_a_variable}}"))
        ok, message = panel.validate()
        assert not ok
        assert "not_a_variable" in message
    finally:
        panel.deleteLater()


def _sequence_with(command):
    from mtkgui.gui.yamlbuild.fct_build import FctSequence, FctStep
    return FctSequence(name="FCT", steps=[
        FctStep(name="cmd", category="Console", type="serial",
                channel="ser1", command=command,
                expect_pass=["OK"])])


def test_help_documents_all_supported_run_variables():
    """The Node 06 Help page must list every supported static token."""
    doc = (Path(__file__).resolve().parents[2] /
           "docs/help/steps/06_build_fct_sequence.md").read_text(
               encoding="utf-8")
    for name in STATIC_VARIABLE_NAMES:
        assert "{{" + name + "}}" in doc, name
    for example in ("Console Serial", "Console SSH", "Host PC Terminal",
                    "SFTP Push", "Firmware Flash", "Wi-Fi Scan"):
        assert example in doc


def test_panel_exposes_runtime_serial_ports(qapp):
    panel = BuildFctSequencePanel()
    try:
        panel.set_station_equipment(_equipment())
        panel.set_console_channels([
            {"key": "ser1", "kind": "serial", "port": "COM15"},
            {"key": "ser2", "kind": "serial", "port": "COM14"},
            {"key": "ssh1", "kind": "ssh",
             "host": "192.168.1.50", "username": "root"}])
        names = [panel.run_vars_table.item(row, 0).text()
                 for row in range(panel.run_vars_table.rowCount())]
        row = names.index("ser1_port")
        assert panel.run_vars_table.item(row, 1).text() == "COM15"
        row = names.index("ser2_port")
        assert panel.run_vars_table.item(row, 1).text() == "COM14"
        row = names.index("dut_ssh_ip")
        assert panel.run_vars_table.item(row, 1).text() == "192.168.1.50"
        row = names.index("dut_ssh_user")
        assert panel.run_vars_table.item(row, 1).text() == "root"
    finally:
        panel.deleteLater()
