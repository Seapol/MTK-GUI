# -*- coding: utf-8 -*-
"""Node 07 Apply & Save: the release gate (M203 replaces the Draft page).

The panel is the read-only confirmation desk for nodes 01-06 plus the
single release action.  These tests pin the release preview, the tri-state
indicator and the wizard mount.
"""

from __future__ import annotations

import yaml

from mtkgui.gui.yamlbuild.apply_save_panel import (
    NO_TARGET,
    STATE_EMPTY,
    STATE_RELEASED,
    STATE_UNRELEASED,
    ApplySavePanel,
)
from mtkgui.gui.yamlbuild.model import YamlBuildModel
from mtkgui.gui.yamlbuild.publish import (
    archive_copy,
    build_plan_document,
    plan_filename,
)

#: every required field of the modules that validate_all() checks
_REQUIRED = {
    "design_input": {
        "product_id": "P001", "part_number": "MTK12345",
        "sw_version": "1.2.3", "hw_version": "A",
        "batch": "MP (Production)",
    },
    "instruments": {
        "psu_visa": "TCPIP0::192.168.1.20::inst0",
        "daq_visa": "GPIB0::9::INSTR", "dmm_visa": "",
        "self_test": "true",
    },
    "parse_ict": {"netlist_file": "design.net"},
    "fct_build": {"flow_steps": "step1\nstep2",
                  "yield_threshold_pct": "98.0",
                  "exception_branch": "stop", "case_link": ""},
}


def valid_model() -> YamlBuildModel:
    model = YamlBuildModel()
    model.enable_all()
    for key, params in _REQUIRED.items():
        model.set_params(key, {**model.get_params(key), **params})
    return model


def locked_model() -> YamlBuildModel:
    """A model whose every required node is locked and released."""
    model = valid_model()
    from mtkgui.gui.yamlbuild.publish import release_required_keys
    for key in release_required_keys(model):
        model.set_locked(key, True)
    model.mark_released()
    return model


def test_panel_target_is_the_release_file():
    model = valid_model()
    panel = ApplySavePanel()
    panel.set_values(model)
    assert panel.edit_target.isReadOnly()
    # the shown path is the project folder + the canonical release name,
    # never a Draft name
    assert panel.edit_target.text().endswith(
        plan_filename(model, "release"))
    assert "Draft" not in panel.edit_target.text()
    # M170: the duplicate save buttons are gone; Browse is the only
    # target control
    assert not hasattr(panel, "btn_apply")
    assert not hasattr(panel, "btn_save_as")
    assert not hasattr(panel, "btn_export_sheet")


def test_preview_is_the_release_document():
    model = locked_model()
    panel = ApplySavePanel()
    panel.set_values(model)
    assert panel.preview.isReadOnly()
    assert panel.yaml_text().startswith("yaml_build:")
    preview = yaml.safe_load(panel.yaml_text())
    expected = build_plan_document(model, "release")
    # timestamps differ between the two calls - compare the rest
    for key in ("created_at", "released_at"):
        preview["plan"].pop(key, None)
        expected["plan"].pop(key, None)
    assert preview == expected
    assert preview["plan"]["kind"] == "release"
    assert preview["plan"]["locked"] is True
    assert "Draft" not in panel.yaml_text()


def test_empty_model_reports_the_errors_and_no_target():
    model = YamlBuildModel()
    panel = ApplySavePanel()
    panel.set_values(model)
    assert panel.lbl_status.text().startswith("Validation:")
    assert "error(s)" in panel.lbl_status.text()
    assert panel.validate()[0] is False
    # Design Input is empty, so no release name exists yet
    assert panel.edit_target.text() == NO_TARGET
    assert panel.lbl_errors.text()


def test_release_state_is_a_three_state_indicator():
    model = YamlBuildModel()
    panel = ApplySavePanel()
    panel.set_values(model)
    assert panel.release_state() == STATE_EMPTY

    model = valid_model()
    panel.set_values(model)
    # content exists, nothing locked
    assert panel.release_state() == STATE_UNRELEASED

    from mtkgui.gui.yamlbuild.publish import release_required_keys
    for key in release_required_keys(model):
        model.set_locked(key, True)
    # all locked, still not released
    assert panel.release_state() == STATE_UNRELEASED

    model.mark_released()
    panel.refresh()
    assert panel.release_state() == STATE_RELEASED
    assert panel.state_text() == f"RELEASED · rev-{model.plan_version}"

    # any upstream unlock drops it straight back
    model.set_locked("parse_ict", False)
    assert panel.release_state() == STATE_UNRELEASED

    # a revision change after the release is also not released any more
    model.set_locked("parse_ict", True)
    model.mark_released()
    model.set_plan_version("1.0.1")
    assert panel.release_state() == STATE_UNRELEASED


def test_upstream_rows_show_valid_locked_and_skipped():
    model = valid_model()
    # ICT only: 03 / 06 are out of scope
    model.set_params("design_input", {
        **model.get_params("design_input"), "fct_block_enabled": "false"})
    panel = ApplySavePanel()
    panel.set_values(model)
    assert panel.required_keys() == ("design_input", "parse_ict",
                                     "equipment", "build_ict")
    assert panel._row_status["build_fct"].text() == "SKIPPED"
    assert panel._row_status["firmware"].text() == "SKIPPED"
    assert panel._row_status["parse_ict"].text() == "NOT LOCKED"
    assert panel.lbl_summary.text() == "0 / 4 required nodes valid + locked"


def test_archive_copy_is_the_same_helper_as_publish():
    # the panel must archive through publish.archive_copy, not a copy
    import mtkgui.gui.yamlbuild.apply_save_panel as panel_module

    assert panel_module.archive_copy is archive_copy


def test_wizard_mounts_the_real_panel():
    from mtkgui.gui.yamlbuild import steps_v2 as sv
    from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard

    model = valid_model()
    wizard = YamlBuildWizard(model=model)
    assert isinstance(wizard._panels.get("apply_save"), ApplySavePanel)
    assert sv.PLACEHOLDER_STEPS == frozenset()
    assert sv.STEP_BY_KEY["apply_save"].kind == "panel"
    panel = wizard._panels["apply_save"]
    assert panel.edit_target.text().endswith(
        plan_filename(model, "release"))
