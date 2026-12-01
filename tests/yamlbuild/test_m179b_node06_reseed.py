# -*- coding: utf-8 -*-
"""M179b: node 06 re-derives its power rows whenever it is entered."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    SOURCE_ADAPTER, SOURCE_PSU)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def _names(wizard) -> list[str]:
    panel = wizard._panels["build_fct"]
    return [s.name for s in panel.sequence().steps]


def _set_source(wizard, source: str, prompt: str) -> None:
    eq = wizard.model.get_equipment_config()
    eq.source = source
    eq.prompt_fct_on = prompt
    wizard.model.set_equipment_config(eq)


def test_node06_is_not_stale_after_the_source_switches_to_adapter(qapp):
    wizard = YamlBuildWizard()
    try:
        assert "Power On DUT" in _names(wizard)
        _set_source(wizard, SOURCE_ADAPTER, "Supply J45 and J67, press Go")
        wizard.goto("build_fct")
        names = _names(wizard)
        assert "Power On DUT" not in names
        assert "Power Off DUT" not in names
        assert any("Supply J45 and J67" in n for n in names)
    finally:
        wizard.deleteLater()
        app_drain(qapp)


def test_node06_picks_the_new_prompt_after_switching_back_to_psu(qapp):
    wizard = YamlBuildWizard()
    try:
        _set_source(wizard, SOURCE_ADAPTER, "adaptor text")
        wizard.goto("build_fct")
        _set_source(wizard, SOURCE_PSU, "psu text")
        wizard.goto("build_fct")
        names = _names(wizard)
        assert "Power On DUT" in names
        assert "Power Off DUT" in names
        assert any("psu text" in n for n in names)
        assert not any("adaptor text" in n for n in names)
    finally:
        wizard.deleteLater()
        app_drain(qapp)


def test_re_entry_does_not_duplicate_the_power_rows(qapp):
    wizard = YamlBuildWizard()
    try:
        wizard.goto("build_fct")
        first = _names(wizard)
        wizard.goto("build_fct")
        assert _names(wizard) == first
        assert first.count("Power On DUT") == 1
        assert first.count("Power Off DUT") == 1
    finally:
        wizard.deleteLater()
        app_drain(qapp)


def app_drain(qapp) -> None:
    for _ in range(3):
        qapp.processEvents()
