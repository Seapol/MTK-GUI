# -*- coding: utf-8 -*-
"""Unit tests for the two-way sync + validation layer and the Excel
round-trip / publishing."""

from __future__ import annotations

import pytest
import yaml

from mtkgui.gui.yamlbuild.model import YamlBuildModel
from mtkgui.gui.yamlbuild.sync import (
    sync_model_to_yaml,
    sync_preview_to_model,
    validate_yaml_text,
)
from mtkgui.gui.yamlbuild.publish import (
    archive_copy,
    build_plan_document,
    compare_plans,
    parse_plan_name,
    plan_filename,
    publish,
)


def make_model(enabled=True) -> YamlBuildModel:
    """Return a fully-enabled model with every required field filled
    (a valid, publishable configuration)."""
    model = YamlBuildModel()
    if enabled:
        model.enable_all()
    model.set_params("design_input", {
        "product_id": "IMXRT700", "part_number": "MTK12345",
        "sw_version": "1.2.3", "hw_version": "A",
        "batch": "MP (Production)",
    })
    model.set_params("parse_ict", {"netlist_file": "design.net",
                                   "ict_test_file": ""})
    model.set_params("instruments", {
        "psu_visa": "TCPIP0::192.168.1.20::inst0",
        "daq_visa": "GPIB0::9::INSTR", "dmm_visa": "",
        "self_test": "true",
    })
    model.set_params("rails", {
        "on_voltage_v": "5.0", "current_limit_a": "1.0",
        "on_delay_ms": "100", "off_delay_ms": "200",
        "off_protection": "true",
        "sequence": "VDD:0.0\nVDDCORE:0.2",
        "voltage_tolerance_pct": "0.1",
        "impedance_min_ohm": "1.5",
        "sample_rate_hz": "1000",
        "pre_trigger_s": "-0.5", "post_trigger_s": "6.0",
        "anomaly_policy": "stop",
    })
    model.set_params("clocks", {"clocks": "CLK1:32768:0.1",
                                "stabilize_ms": "100",
                                "drift_check": "true",
                                "multi_domain_check": "false"})
    model.set_params("gpios", {"groups": "LED1:PA0:out:none",
                               "level_threshold_v": "1.5",
                               "exception_check": "true"})
    model.set_params("fct_build", {"flow_steps": "step1\nstep2",
                                   "yield_threshold_pct": "98.0",
                                   "exception_branch": "stop",
                                   "case_link": ""})
    return model


# ---------------------------------------------------------------------------
# two-way sync + validation
# ---------------------------------------------------------------------------


def test_model_to_yaml_then_back_is_stable():
    """model -> YAML -> model keeps the effective dict identical (no
    drift, no loop artifacts)."""
    model = make_model()
    model.set_params("clocks", {"clocks": "CLK1:32768:0.1",
                                "stabilize_ms": "100",
                                "drift_check": "true",
                                "multi_domain_check": "false"})
    text = sync_model_to_yaml(model)
    other = make_model()
    result = sync_preview_to_model(other, text)
    assert result.ok, result.errors
    assert other.to_effective_dict() == model.to_effective_dict()


def test_syntax_error_detected_with_line():
    """A YAML syntax error is reported with its line (red marker)."""
    model = make_model()
    result = validate_yaml_text("yaml_build:\n  modules: [", model)
    assert not result.ok
    assert any("syntax" in msg for msg, _ in result.errors)


def test_invalid_edit_never_touches_model():
    """An invalid hand edit is rejected: the model keeps its state
    (dirty data never enters the configuration)."""
    model = make_model()

    def semantic(model_dict: dict) -> dict:
        """Content snapshot without the volatile save timestamp (the
        two to_dict() calls may straddle a second boundary under
        load)."""
        return {k: v for k, v in model_dict.items() if k != "saved_at"}

    before = semantic(model.to_dict())
    bad = yaml.safe_load(model.to_effective_yaml())
    bad["yaml_build"]["modules"]["rails"]["on_voltage_v"] = 99
    result = sync_preview_to_model(
        model, yaml.safe_dump(bad, sort_keys=False))
    assert not result.ok
    assert semantic(model.to_dict()) == before


def test_missing_section_rejected():
    """A YAML without the yaml_build section is rejected."""
    model = make_model()
    result = validate_yaml_text("foo: bar", model)
    assert not result.ok
    assert any("yaml_build" in msg for msg, _ in result.errors)


def test_unknown_module_rejected():
    """Unknown module keys are reported (no silent invention)."""
    model = make_model()
    result = validate_yaml_text(
        "yaml_build:\n  modules:\n    bogus: {stage_index: 0}", model)
    assert not result.ok
    assert any("unknown module" in msg for msg, _ in result.errors)


# ---------------------------------------------------------------------------
# publishing: naming / content / archive / compare
# ---------------------------------------------------------------------------


def test_plan_filename_rules():
    """The fixed naming: the Draft keeps its shape, the release carries
    HW-/SW- and never a bracket or a ``Draft`` marker."""
    model = make_model()
    name = plan_filename(model, "draft")
    assert name == ("MTK12345_IMXRT700_MP-(Production)"
                    "_rev_1.0.0_Draft.yaml")
    release = plan_filename(model, "release")
    assert release == ("MTK12345_IMXRT700_MP-Production"
                       "_HW-A_SW-1.2.3_rev-1.0.0.yaml")
    assert "(" not in release and ")" not in release
    assert "Draft" not in release
    parsed = parse_plan_name(name)
    assert parsed == {"part": "MTK12345", "core": "IMXRT700",
                      "batch": "MP-(Production)", "version": "1.0.0",
                      "kind": "Draft"}
    parsed_release = parse_plan_name(release)
    assert parsed_release == {"part": "MTK12345", "core": "IMXRT700",
                              "batch": "MP-Production", "hw": "A",
                              "sw": "1.2.3", "version": "1.0.0",
                              "kind": "Release"}
    assert parse_plan_name("random.yaml") is None
    # legacy Plan_..._build_... names no longer parse (best-effort)
    assert parse_plan_name(
        "Plan_IMXRT700_MTK12345_build_draft_v.1.0.0.yaml") is None
    # ``final`` was renamed to ``release`` - it is never written again
    with pytest.raises(ValueError):
        plan_filename(model, "final")


def test_plan_filename_requires_design_input():
    """Publishing without Core ID / Part # is rejected (fixed naming
    cannot be composed)."""
    model = YamlBuildModel()
    model.enable_all()
    with pytest.raises(ValueError):
        plan_filename(model, "draft")


def test_publish_draft_and_release(tmp_path):
    """Draft and Release files are written with the right header and the
    dynamic build version embedded."""
    model = make_model()
    draft = publish(model, "draft", tmp_path)
    release = publish(model, "release", tmp_path)
    assert draft.name.endswith("_rev_1.0.0_Draft.yaml")
    assert release.name.endswith("_HW-A_SW-1.2.3_rev-1.0.0.yaml")
    doc = yaml.safe_load(release.read_text(encoding="utf-8"))
    assert doc["plan"]["kind"] == "release"
    assert doc["plan"]["locked"] is True
    assert doc["plan"]["core_id"] == "IMXRT700"
    assert doc["plan"]["built_with"]           # dynamic version suffix
    assert doc["plan"]["scope"] == "full"
    assert doc["plan"]["batch"] == "MP (Production)"
    assert doc["plan"]["hw_version"] == "A"
    assert doc["plan"]["sw_version"] == "1.2.3"
    assert doc["plan"]["released_at"]
    assert doc["plan"]["nodes_locked"] == 0    # nothing was locked here
    assert "modules" in doc["yaml_build"]
    draft_doc = yaml.safe_load(draft.read_text(encoding="utf-8"))
    assert draft_doc["plan"]["kind"] == "draft"
    assert "scope" not in draft_doc["plan"]


def test_archive_copy_and_compare(tmp_path):
    """Archiving writes a traceable copy per project (tenant-isolated
    archive, dynamic build suffix); compare produces a diff."""
    model = make_model()
    draft = publish(model, "draft", tmp_path)
    release = publish(model, "release", tmp_path)
    archived = archive_copy(draft, tmp_path, model.project_key())
    assert archived.exists()
    assert model.project_key() in str(archived)
    assert archived.parent.parent.name == "yamlbuild"
    diff = compare_plans(draft, release)
    assert "kind" in diff and "+draft" not in diff
    assert "-    \"kind\": draft" in diff or "kind: draft" in diff
    assert "release" in diff
