# -*- coding: utf-8 -*-
"""M180: the first data row is never clipped by the header / font."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    EquipmentConfig,
)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

POWER = ["DC_5V_IN", "VDD_3V3", "VDDN", "PMIC_LDO3_1V2_OUT",
         "VDD1", "VDD2"]
TABLES = (("rgnd", "rgnd_table"), ("clock", "clock_table"),
          ("rails", "rails_table"))


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _wizard() -> YamlBuildWizard:
    wizard = YamlBuildWizard()
    config = EquipmentConfig()
    config.check_run = True
    wizard.model.set_equipment_config(config)
    details = {net: {"test_point": f"TP{i}.1", "nominal": "",
                     "limits": "> 10"}
               for i, net in enumerate(POWER, start=1)}
    details["CLK_32K"] = {"test_point": "TP20.1", "nominal": "32kHz",
                          "limits": ""}
    wizard.model.set_parsed_nets({
        "route": "excel", "gate_ok": True, "gate_error": "",
        "power_nets": POWER, "clock_nets": ["CLK_32K"],
        "gnd_nets": [], "other_nets": [], "net_details": details})
    wizard.goto("equipment")
    panel = wizard._panels["equipment"]
    panel._screen_geometry = lambda: QRect(0, 0, 1920, 1080)
    return wizard


def _open_equipment_dialog(wizard: YamlBuildWizard, qapp):
    """Open node 04 through the current wizard dialog path."""
    captured: dict = {}
    real_exec = QDialog.exec

    def fake_exec(dlg):
        dlg.show()
        qapp.processEvents()
        captured["dialog"] = dlg
        return 0

    QDialog.exec = fake_exec
    try:
        wizard._open_step_dialog("equipment")
    finally:
        QDialog.exec = real_exec
    return captured["dialog"]


def test_first_data_row_is_below_the_header(qapp):
    wizard = _wizard()
    try:
        panel = wizard._panels["equipment"]
        dialog = _open_equipment_dialog(wizard, qapp)
        try:
            for index, (key, attr) in enumerate(TABLES):
                panel.ict_tabs.setCurrentIndex(index)
                qapp.processEvents()
                table = getattr(panel, attr)
                assert table.rowCount() > 0, key
                rect = table.visualItemRect(table.item(0, 0))
                # visualItemRect is viewport-relative; map it to the table so
                # the comparison with the header height is meaningful
                top = table.viewport().mapTo(table, rect.topLeft()).y()
                assert top >= table.horizontalHeader().height(), key
                assert rect.top() >= 0, key
        finally:
            dialog.reject()
    finally:
        wizard.deleteLater()


def test_first_row_height_fits_the_font(qapp):
    wizard = _wizard()
    try:
        panel = wizard._panels["equipment"]
        dialog = _open_equipment_dialog(wizard, qapp)
        try:
            for index, (key, attr) in enumerate(TABLES):
                panel.ict_tabs.setCurrentIndex(index)
                qapp.processEvents()
                table = getattr(panel, attr)
                assert table.rowHeight(0) >= \
                    table.fontMetrics().height() + 8, key
                # a theme font change re-applies the row height (proven defect:
                # before M180 the 30 px row kept a 26 px font -> 4 px clipped)
                qapp.setStyleSheet("QTableWidget { font-size: 22px; }")
                qapp.processEvents()
                assert table.fontMetrics().height() > 20, key
                assert table.rowHeight(0) >= \
                    table.fontMetrics().height() + 8, key
                qapp.setStyleSheet("")
                qapp.processEvents()
        finally:
            dialog.reject()
    finally:
        qapp.setStyleSheet("")
        wizard.deleteLater()
