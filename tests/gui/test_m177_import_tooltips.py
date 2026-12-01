# -*- coding: utf-8 -*-
"""M177: the import buttons say what SPF, NET and BOM really do."""
from __future__ import annotations

from mtkgui.gui.yamlbuild.design_input_panel import (
    BOM_TOOLTIP,
    NET_TOOLTIP,
    SPF_TOOLTIP,
)


def test_spf_tooltip_states_the_do_not_test_verdict_and_the_stale_netlist_warning():
    assert "not_tested" in SPF_TOOLTIP
    assert "NET export may be stale" in SPF_TOOLTIP


def test_spf_tooltip_says_a_pdf_is_a_name_index_only():
    assert "name index only" in SPF_TOOLTIP


def test_net_tooltip_states_the_member_evidence_and_the_no_netlist_fallback():
    assert "member tokens" in NET_TOOLTIP
    assert "no inlet refdes" in NET_TOOLTIP


def test_bom_tooltip_states_the_description_evidence_and_the_amp_fallback():
    assert "description" in BOM_TOOLTIP
    assert "1.0 A" in BOM_TOOLTIP


def test_every_tooltip_states_that_only_the_path_is_recorded_in_the_yaml():
    assert "design_input.spf_file" in SPF_TOOLTIP
    assert "design_input.net_file" in NET_TOOLTIP
    assert "design_input.bom_file" in BOM_TOOLTIP


def test_every_import_button_carries_its_tooltip(qapp):
    from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard
    wizard = YamlBuildWizard()
    try:
        panel = wizard._panels["design_input"]
        assert panel.btn_import_spf.toolTip() == SPF_TOOLTIP
        assert panel.btn_import_net.toolTip() == NET_TOOLTIP
        assert panel.btn_import_bom.toolTip() == BOM_TOOLTIP
        tooltips = [panel.btn_import_spf.toolTip(),
                    panel.btn_import_net.toolTip(),
                    panel.btn_import_bom.toolTip()]
        assert all(t.strip() for t in tooltips)
        assert len(set(tooltips)) == 3
    finally:
        wizard.deleteLater()
