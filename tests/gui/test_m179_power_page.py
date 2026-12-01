# -*- coding: utf-8 -*-
"""M179 A: node 04 is a prompt editor, not an input model."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QGroupBox,
    QLabel,
    QPlainTextEdit,
)

from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    DEFAULT_PROMPT_FCT_ON,
    DEFAULT_PROMPT_OFF,
    DEFAULT_PROMPT_ON,
)
from mtkgui.gui.yamlbuild.equipment_panel import (  # noqa: E402
    EquipmentConfigPanel,
    dialog_clipping,
)

ICT_LABEL = "ICT power-up prompt · one line = one GoStop"
FCT_LABEL = "FCT power-up prompt · one line = one GoStop"
OFF_LABEL = ("Power-off prompt · used when MTK does not control "
             "the DUT supply")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _panel() -> EquipmentConfigPanel:
    return EquipmentConfigPanel()


def test_node04_has_no_inputs_table(qapp):
    panel = _panel()
    try:
        assert not hasattr(panel, "inputs_table")
        assert not hasattr(panel, "card_inputs")
        titles = [box.title()
                  for box in panel.page("power").findChildren(QGroupBox)]
        assert "Main power inputs" not in titles
    finally:
        panel.deleteLater()


def test_node04_has_three_prompt_boxes(qapp):
    panel = _panel()
    try:
        for box in (panel.prompt_on, panel.prompt_fct_on,
                    panel.prompt_off):
            assert isinstance(box, QPlainTextEdit)
        assert panel.prompt_on.toPlainText() == DEFAULT_PROMPT_ON
        assert panel.prompt_fct_on.toPlainText() == DEFAULT_PROMPT_FCT_ON
        assert panel.prompt_off.toPlainText() == DEFAULT_PROMPT_OFF
        texts = {label.text()
                 for label in panel.page("power").findChildren(QLabel)}
        assert {ICT_LABEL, FCT_LABEL, OFF_LABEL} <= texts
    finally:
        panel.deleteLater()


def test_ict_and_fct_prompts_are_independent(qapp):
    panel = _panel()
    try:
        panel.prompt_on.setPlainText("Line one\nLine two")
        assert panel._config.prompt_on == "Line one\nLine two"
        assert panel._config.prompt_fct_on == DEFAULT_PROMPT_FCT_ON
        panel.prompt_fct_on.setPlainText("FCT line")
        assert panel._config.prompt_fct_on == "FCT line"
        assert panel._config.prompt_on == "Line one\nLine two"
        assert panel._config.prompt_off == DEFAULT_PROMPT_OFF
    finally:
        panel.deleteLater()


def test_fct_prompt_is_greyed_when_the_fct_block_is_off(qapp):
    panel = _panel()
    try:
        panel.set_flow_flags(True, False)
        assert panel.prompt_on.isEnabled() is True
        assert panel.prompt_fct_on.isEnabled() is False
        panel.set_flow_flags(False, True)
        assert panel.prompt_on.isEnabled() is False
        assert panel.prompt_fct_on.isEnabled() is True
        # the power-off prompt serves both flows and is never greyed
        assert panel.prompt_off.isEnabled() is True
    finally:
        panel.deleteLater()


@pytest.mark.parametrize("screen, cap", [
    ((1920, 1080), 972),
    ((1440, 900), 810),
])
def test_dialog_fits_ninety_percent_on_1080_and_900(qapp, screen, cap):
    panel = _panel()
    try:
        panel._config.check_run = True
        panel._screen_geometry = lambda: QRect(0, 0, *screen)
        dialog = panel.open_module("power")
        assert dialog is not None
        qapp.processEvents()
        assert dialog.height() <= cap
        assert dialog_clipping(dialog) == []
    finally:
        panel.deleteLater()
