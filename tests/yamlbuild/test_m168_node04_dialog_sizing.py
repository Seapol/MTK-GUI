# -*- coding: utf-8 -*-
"""M168: the node-04 dialogs size from the real layout.

Every module dialog used to be sized from the DETACHED page before it was
placed in the dialog layout (wrapped text + grids did not count) and the
minimum was capped at 480 px, so Peripherals opened at 274 px - 9 px
below its own minimum - with the Benched-peripherals card cut mid-row.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QTableWidget,
)

from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    EquipmentConfig,
)
from mtkgui.gui.yamlbuild.equipment_panel import (  # noqa: E402
    EquipmentConfigPanel,
    MODULES,
    PERIPHERAL_LABELS,
    dialog_clipping,
)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

KEYS = tuple(module[0] for module in MODULES)
POWER = ["DC_5V_IN", "VDD_3V3", "VDDN", "PMIC_LDO3_1V2_OUT",
         "VDD1", "VDD2"] + [f"VDD_RAIL_{i:02d}" for i in range(1, 11)]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _wizard() -> YamlBuildWizard:
    """A wizard whose node 04 carries a seeded 96317-shape plan."""
    wizard = YamlBuildWizard()
    config = EquipmentConfig()
    config.check_run = True
    wizard.model.set_equipment_config(config)
    details = {net: {"test_point": f"TP{i}.1",
                     "nominal": "", "limits": "> 10"}
               for i, net in enumerate(POWER, start=1)}
    details["CLK_32K"] = {"test_point": "TP20.1", "nominal": "32kHz",
                          "limits": ""}
    wizard.model.set_parsed_nets({
        "route": "excel", "gate_ok": True, "gate_error": "",
        "power_nets": POWER, "clock_nets": ["CLK_32K"],
        "gnd_nets": [], "other_nets": [], "net_details": details})
    wizard.goto("equipment")
    return wizard


def _open(panel, key: str, qapp):
    dialog = panel.open_module(key)
    assert dialog is not None, key
    dialog.show()
    qapp.processEvents()
    return dialog


# ------------------------------------------------------------- the clipping
def test_node04_dialogs_open_without_clipping(qapp):
    wizard = _wizard()
    try:
        panel = wizard._panels["equipment"]
        for key in KEYS:
            dialog = _open(panel, key, qapp)
            assert dialog_clipping(dialog) == [], key
            assert dialog.height() >= \
                dialog.layout().minimumSize().height(), key
            dialog.close()
    finally:
        wizard.deleteLater()


def test_peripheral_rows_show_all_four_entries(qapp):
    wizard = _wizard()
    try:
        panel = wizard._panels["equipment"]
        dialog = _open(panel, "periph", qapp)
        labels = [panel.periph_labels[key]
                  for key, _label in PERIPHERAL_LABELS]
        states = [panel.periph_states[key]
                  for key, _label in PERIPHERAL_LABELS]
        assert [label.text() for label in labels] == [
            "Wi-Fi (Host PC Wi-Fi adapter)",
            "Bluetooth (Host PC Bluetooth adapter)",
            "Router (bench router)",
            "DUT serial console (USB on Host PC)",
        ]
        spacing = labels[0].fontMetrics().lineSpacing()
        for label, state in zip(labels, states):
            assert label.isVisible() and state.isVisible()
            assert label.height() >= 2 * spacing
            assert state.text() == "off"
        # rows never overlap: compare row 0 with row 1 in the same column
        for index in (0, 1):
            top = labels[index]
            below = labels[index + 2]
            y_top = top.mapTo(dialog, QPoint(0, 0)).y()
            y_below = below.mapTo(dialog, QPoint(0, 0)).y()
            assert y_top + top.height() <= y_below
        dialog.close()
    finally:
        wizard.deleteLater()


def test_dialog_width_is_clamped_to_the_available_screen(qapp):
    wizard = _wizard()
    try:
        panel = wizard._panels["equipment"]
        panel._screen_geometry = lambda: QRect(0, 0, 800, 800)
        for key in ("rgnd", "clock", "rails"):
            dialog = _open(panel, key, qapp)
            assert dialog.width() <= 720, (key, dialog.width())
            assert dialog.width() <= 800, key
            tables = dialog.findChildren(QTableWidget)
            assert tables, key
            for table in tables:
                assert table.horizontalScrollBarPolicy() == \
                    Qt.ScrollBarPolicy.ScrollBarAsNeeded
            dialog.close()
    finally:
        wizard.deleteLater()


def test_dialog_height_is_content_driven(qapp):
    wizard = _wizard()
    try:
        panel = wizard._panels["equipment"]
        dialog = _open(panel, "periph", qapp)
        hint = max(dialog.layout().sizeHint().height(),
                   dialog.layout().minimumSize().height())
        assert dialog.height() >= hint
        assert dialog.height() > 274        # the measured clipped height
        dialog.close()
    finally:
        wizard.deleteLater()
