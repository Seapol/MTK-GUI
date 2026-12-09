# -*- coding: utf-8 -*-
"""M172: the SPF drawing drives more algorithms.

Two sources, two strengths: a text SPF parses fully (nets / members /
components / pin attributes), a Smart PDF only answers "does this name
appear".  The drawing feeds the node-02 auto-generated net check, the
pin-type classification, the node-01 BOM reconciliation and the node-04
input-rail evidence.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.apply_save_panel import (  # noqa: E402
    ApplySavePanel,
)
from mtkgui.gui.yamlbuild.design_input_panel import (  # noqa: E402
    DesignInputPanel,
)
from mtkgui.gui.yamlbuild.station_resource import (  # noqa: E402
    detect_power_inputs,
)
from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402
from mtkgui.gui.yamlbuild.spf_flow import (  # noqa: E402
    auto_generated_nets,
    board_name_mismatch,
    bom_spf_diff,
    build_spf_model,
    classification_conflicts,
    schematic_only_nets,
    spf_net_names,
)
from mtkgui.gui.yamlbuild.wizard_shell import (  # noqa: E402
    YamlBuildWizard,
)
from mtkgui.ict.netparse import read_text_any_encoding  # noqa: E402
from mtkgui.ict.netparse.parser import parse_testable_nets  # noqa: E402
from mtkgui.ict.netparse.rules import classify_net  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "NET-96317_A.net"

#: hand-written Concept-HDL text SPF (never a customer file)
TEXT_SPF = """# Concept-HDL SPF export
[Document]
Revision: A

[Drawing]
FRDM-IMXRT700 CPU Board

[Component]
U1 ; MIMXRT798S
J45 ; CON PWR PLUG

[Net]
DC_5V_IN J45.1@PWR_IN F1.2@PWR
GND U1.1@GND R1.2
CLK_24M U1.10@CLOCK
"""

#: small NET fixture: two real nets + two Allegro auto-generated names
SMALL_NET = """Allegro Report
Net Name,Net Pins
DC_5V_IN,F1.2 J45.1 U1.1
CLK_24M,U1.10
N101,U3.1
N102,U3.2
"""

#: the 96317 BOM entries the evidence strings name (M171 fixture)
BOM = {
    "F1": {"part_number": "FUSE",
           "description": "FUSE FAST ACTING 5A 32V"},
    "J45": {"part_number": "CON",
            "description": "CON 1 PWR PLUG RA TH 6A 35V"},
}


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


# ------------------------------------------------------------- ingest
def test_text_spf_populates_nets_components_and_pin_types(qapp, tmp_path):
    panel = DesignInputPanel()
    try:
        payloads: list[dict] = []
        panel.spf_parsed.connect(payloads.append)
        path = tmp_path / "SPF-96317_revA.spf"
        path.write_text(TEXT_SPF, encoding="utf-8")
        panel._spf_apply(TEXT_SPF, str(path))
        spf = payloads[-1]["spf"]
        assert spf["source"] == "text"
        assert set(spf["nets"]) == {"DC_5V_IN", "GND", "CLK_24M"}
        assert ["U1", "MIMXRT798S"] in spf["components"]
        assert ["J45", "CON"] in spf["components"]
        assert spf["pin_types"]["DC_5V_IN"] == {
            "J45.1": "PWR_IN", "F1.2": "PWR"}
        # node 01 shows the ingest summary (M172 §2.1)
        assert "3 nets · 2 components (text)" in panel.lbl_spf.text()
    finally:
        panel.deleteLater()


def test_pdf_spf_only_builds_a_name_index(qapp):
    spf = build_spf_model(
        "FRDM-IMXRT700 drawing text VDD_3V3 GND CLK_24M",
        "pdf", page_count=38, drawing_title="FRDM-IMXRT700")
    assert spf["source"] == "pdf"
    assert spf["nets"] == {} and spf["components"] == []
    assert spf["pin_types"] == {}
    assert spf["page_count"] == 38
    assert "VDD_3V3" in spf["text_index"]
    # only an exact name found in the drawing text is "on the schematic"
    assert spf_net_names(spf, ["VDD_3V3", "NOPE_9"]) == {"VDD_3V3"}


def test_spf_parse_error_is_a_warning_not_an_import_failure(qapp):
    panel = DesignInputPanel()
    try:
        logs: list[tuple[str, str]] = []
        payloads: list[dict] = []
        panel.task_log.connect(lambda level, msg: logs.append((level, msg)))
        panel.spf_parsed.connect(payloads.append)
        panel._spf_apply("random garbage, no sections", "garbage.spf")
        # the import itself succeeded - only the checks are skipped
        assert panel.spf_path == "garbage.spf"
        assert any(level == "WARNING" and "SPF parse warning" in msg
                   for level, msg in logs)
        assert payloads and payloads[-1]["spf"] == {}
        assert "unparsed" in panel.lbl_spf.text()
    finally:
        panel.deleteLater()


# ------------------------------------------------------- Task 6 in v2
def _wizard_with_parse(net_text: str = SMALL_NET):
    """A wizard whose node 02 already parsed *net_text*."""
    wizard = YamlBuildWizard(model=YamlBuildModel())
    panel = wizard._panels["parse_ict"]
    panel.load_route_a(parse_testable_nets(net_text))
    return wizard, panel


def test_auto_generated_nets_are_do_not_test_with_the_tag(qapp):
    wizard, panel = _wizard_with_parse()
    logs: list[tuple[str, str]] = []
    wizard.task_log.connect(lambda level, msg: logs.append((level, msg)))
    try:
        wizard.model.imported["spf"] = build_spf_model(TEXT_SPF, "text")
        auto = wizard._apply_spf_check(panel)
        wizard._sync_allocation_nets(panel.state(), auto_generated=auto)
        assert auto == {"N101", "N102"}
        for name in ("N101", "N102"):
            assert wizard.model.imported["testable_nets"][name].get(
                "auto_generated") is True
            assert any(
                level == "WARNING" and msg == (
                    f"net {name}: not found in SPF - Allegro auto-generated "
                    "net, locked Do Not Test")
                for level, msg in logs)
        assert "DC_5V_IN" not in auto and "CLK_24M" not in auto
        # the summary line names the count (§2.2)
        assert panel.lbl_summary.text().endswith(
            "SPF check: 2 auto-generated nets set Do Not Test")
        # the tag is carried into the YAML (today's auto_generated tag)
        design = wizard.model.to_effective_dict()["yaml_build"][
            "design_data"]["testable_nets"]
        assert design["N101"]["auto_generated"] is True
    finally:
        wizard.deleteLater()


def test_spf_check_override_keeps_generated_nets_testable(qapp):
    wizard, panel = _wizard_with_parse()
    try:
        wizard.model.imported["spf"] = build_spf_model(TEXT_SPF, "text")
        panel.set_spf_override(True)
        wizard._on_spf_override(panel, True)
        assert not any(
            info.get("auto_generated")
            for info in wizard.model.imported["testable_nets"].values())
        design = wizard.model.to_effective_dict()["yaml_build"][
            "design_data"]
        assert design["spf_check_override"] is True
        assert "kept testable (override)" in panel.lbl_summary.text()
    finally:
        wizard.deleteLater()


def test_no_spf_means_no_auto_generated_marking(qapp):
    wizard, panel = _wizard_with_parse()
    logs: list[tuple[str, str]] = []
    wizard.task_log.connect(lambda level, msg: logs.append((level, msg)))
    try:
        assert wizard._apply_spf_check(panel) == set()
        wizard._sync_allocation_nets(panel.state())
        assert not any(
            info.get("auto_generated")
            for info in wizard.model.imported["testable_nets"].values())
        assert any(msg == (
            "SPF not imported - auto-generated net check skipped")
            for _level, msg in logs)
    finally:
        wizard.deleteLater()


# ---------------------------------------------------- pin types (text)
def test_pin_type_wins_over_the_net_name_and_logs_the_disagreement(qapp):
    by_name = parse_testable_nets(
        "Allegro Report\nNet Name,Net Pins\nUSR_SIG_A,U1.5 R2.2\n")
    assert [rec.name for rec in by_name.others] == ["USR_SIG_A"]
    by_pin = parse_testable_nets(
        "Allegro Report\nNet Name,Net Pins\nUSR_SIG_A,U1.5 R2.2\n",
        spf_pin_types={"USR_SIG_A": "PWR_IN"})
    assert [rec.name for rec in by_pin.power] == ["USR_SIG_A"]
    assert classify_net("USR_SIG_A") == "Signal"
    assert classify_net("USR_SIG_A", spf_pin_type="PWR_IN") == "Power"
    assert classification_conflicts(
        ["USR_SIG_A"], {"USR_SIG_A": "PWR_IN"}) == [
        "net USR_SIG_A: classified Power by SPF pin PWR_IN "
        "(name suggested Signal)"]


# ------------------------------------------------------ reconciliation
def test_bom_spf_diff_lists_the_three_categories(qapp):
    diff = bom_spf_diff(
        [["U1", "MIMXRT798S"], ["R9", "10K"], ["J2", "HDR"]],
        {"U1": {"part_number": "MIMXRT798S"},
         "R9": {"part_number": "100K"},
         "C3": {"part_number": "100N"}})
    assert diff["missing_in_bom"] == ["J2"]
    assert diff["not_on_schematic"] == ["C3"]
    assert diff["part_mismatch"] == [
        {"refdes": "R9", "spf": "10K", "bom": "100K"}]


def test_schematic_nets_missing_from_net_are_reported(qapp):
    spf_nets = {"DC_5V_IN", "STALE_A", "STALE_B"}
    assert schematic_only_nets(spf_nets, ["DC_5V_IN"]) == [
        "STALE_A", "STALE_B"]
    assert auto_generated_nets(
        ["DC_5V_IN", "N101"], spf_nets) == ["N101"]


def test_spf_board_name_mismatch_warns(qapp):
    assert board_name_mismatch("FRDM-IMXRT700", "96317") == \
        "SPF name FRDM-IMXRT700 does not match Core ID 96317"
    assert board_name_mismatch("SCH-96317 CPU Board", "96317") == ""
    assert board_name_mismatch("", "96317") == ""


# ------------------------------------------------- input-rail evidence
def test_input_rail_evidence_includes_the_connector_pin(qapp):
    result = parse_testable_nets(read_text_any_encoding(str(FIXTURE)))
    record = next(rec for rec in result.power if rec.name == "DC_5V_IN")
    # the testable members carry only a probe - the SPF member list must
    # be the one that ranks the rail (fuse F1 + PWR PLUG J45)
    testable = {"DC_5V_IN": {"category": "Power", "members": ["TP1.1"]}}
    spf = {
        "source": "text",
        "nets": {"DC_5V_IN": list(record.members)},
        "pin_types": {"DC_5V_IN": {"J45.1": "PWR_IN"}},
    }
    ways = detect_power_inputs(testable, BOM, spf=spf)
    way = next(item for item in ways if item.net == "DC_5V_IN")
    assert way.tier == 0
    assert way.connector == "J45"
    assert "J45.1 PWR_IN -> DC_5V_IN" in way.evidence
    assert "fuse F1" in way.evidence and "PWR PLUG J45" in way.evidence


# ------------------------------------------------------ node-07 counts
def test_node07_report_names_the_reconciliation_counts(qapp):
    wizard = YamlBuildWizard(model=YamlBuildModel())
    try:
        wizard.model.imported["spf_bom_diff"] = {
            "missing_in_bom": ["J2"],
            "not_on_schematic": ["C3"],
            "part_mismatch": [{"refdes": "R9", "spf": "10K",
                               "bom": "100K"}],
        }
        wizard.model.imported["spf_net_only"] = ["STALE_A"]
        panel = ApplySavePanel()
        panel.set_values(wizard.model)
        text = panel.lbl_spf_report.text()
        assert "1 on the schematic, missing from the BOM" in text
        assert "1 in the BOM, not on the schematic" in text
        assert "1 part number mismatch" in text
        assert "1 nets on the schematic are absent from the netlist" in text
        panel.deleteLater()
    finally:
        wizard.deleteLater()
