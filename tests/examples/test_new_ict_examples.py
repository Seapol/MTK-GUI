# -*- coding: utf-8 -*-
"""Example plans for the medium/simple ICT boards (96317 and 97122).

Both files are produced by ``scripts/build_release_examples.py`` and ship
with their five design files.  They must stay valid release 1.0.0 plans,
keep their authored row counts, and run cleanly in Virtual mode.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest
import yaml

from mtkgui import project_config
from mtkgui.engine.yaml_validation import (
    blocking_issues,
    validate_project_yaml,
)
from mtkgui.gui.yamlbuild.model import YamlBuildModel
from mtkgui.gui.yamlbuild.publish import release_required_keys

REPO = Path(__file__).resolve().parents[2]

EXAMPLES = {
    "96317": {
        "dir": REPO / "examples" / "ict_96317",
        "file": "FRDM-IMXRT700_96317_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml",
        "part": "FRDM-IMXRT700",
        "core": "96317",
        "hw": "Rev A",
        "sw": "Rev A",
        "design": (
            "NET-96317_A.net", "BOM-750-96317.xlsx", "SPF-96317_a.pdf",
            "96317_FRDM-IMXRT700_SPREADSHEET_revA_for production(1).xlsx",
            "MTK_ICT_96317_revC.xlsx",
        ),
        "parsed": (7, 1, 2, 60),
        "rows": 22,
        "enabled": 22,
        "rails": 7,
        "psu": (5.0, 3.0),
    },
    "97122": {
        "dir": REPO / "examples" / "ict_97122",
        "file": "X-RING-OPTIC-ETH_97122_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml",
        "part": "X-RING-OPTIC-ETH",
        "core": "97122",
        "hw": "A",
        "sw": "A",
        "design": (
            "NET-97122_A.net", "BOM-750-97122.xlsx", "spf-97122_A.pdf",
            "97122_X-RING-OPTIC-ETH_SPREADSHEET_revA2.xlsx",
            "MTK_ICT_97122_revA.xlsx",
        ),
        "parsed": (64, 4, 2, 1603),
        "rows": 135,
        "enabled": 95,
        "rails": 12,
        "psu": (12.0, 3.0),
    },
}


def _doc(key: str) -> dict:
    spec = EXAMPLES[key]
    return project_config.load_config(spec["dir"] / spec["file"])


@pytest.mark.parametrize("key", list(EXAMPLES))
def test_release_exists_is_valid_and_locked(key):
    spec = EXAMPLES[key]
    path = spec["dir"] / spec["file"]
    assert path.is_file(), path
    doc = _doc(key)
    plan = doc["plan"]
    assert plan["kind"] == "release"
    assert plan["plan_version"] == "1.0.0"
    assert plan["locked"] is True
    assert plan["scope"] == "ict"
    assert plan["batch"] == "EVT (Proto-1)"
    assert plan["part_number"] == spec["part"]
    assert plan["core_id"] == spec["core"]
    assert (plan["hw_version"], plan["sw_version"]) == (spec["hw"], spec["sw"])
    assert blocking_issues(validate_project_yaml(doc)) == []

    model = YamlBuildModel()
    model.apply_yaml_dict(doc, validate_no_ui=False)
    model.set_params("design_input", doc["yaml_build"]["modules"][
        "design_input"])
    required = release_required_keys(model)
    locks = doc["yaml_build"]["locks"]
    assert set(required) <= {k for k, on in locks.items() if on}


@pytest.mark.parametrize("key", list(EXAMPLES))
def test_parse_rows_rails_and_design_files(key):
    spec = EXAMPLES[key]
    doc = _doc(key)
    section = doc["yaml_build"]
    parsed = section["parsed_nets"]
    assert (len(parsed["power_nets"]), len(parsed["clock_nets"]),
            len(parsed["gnd_nets"]), len(parsed["other_nets"])) == \
        spec["parsed"]
    assert parsed.get("gate_ok") is True

    cases = section["ict_test_cases"]
    assert len(cases) == spec["rows"]
    assert sum(1 for c in cases if c.get("enable", True)) == spec["enabled"]

    rails = section["power_rails_up_sequence"]["rails"]
    assert len(rails) == spec["rails"]
    psu = section["station_resource"]["power_on_off"]["psu"]
    assert (float(psu["voltage"]), float(psu["current_limit"])) == \
        pytest.approx(spec["psu"])

    design = section["modules"]["design_input"]
    for name in spec["design"]:
        assert (spec["dir"] / name).is_file(), spec["dir"] / name
        assert name in {str(value) for value in design.values()}, name


def test_96317_clock_row_is_khz_with_test_point():
    doc = _doc("96317")
    cases = doc["yaml_build"]["ict_test_cases"]
    clocks = [c for c in cases if c["name"].startswith("Clock Hz - ")]
    assert len(clocks) == 1
    clock = clocks[0]
    assert clock["name"] == "Clock Hz - DMIC_CLK (TP_C2)"
    assert clock["unit"] == "kHz"
    assert (clock["threshold_min"], clock["threshold_max"]) == (
        "3071.846", "3072.154")


def test_97122_has_40_disabled_voltage_rows_with_reason():
    doc = _doc("97122")
    cases = doc["yaml_build"]["ict_test_cases"]
    disabled = [c for c in cases if not c.get("enable", True)]
    assert len(disabled) == 40
    assert all(c["unit"] == "V" for c in disabled)
    assert all("No limit sourced" in str(c.get("comment") or "")
               for c in disabled)


@pytest.mark.parametrize("key", list(EXAMPLES))
def test_example_loads_and_runs_virtual_clean(key, monkeypatch):
    pytest.importorskip("PySide6")
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("MTK_SMOKE_NO_REPORT", "1")
    from PySide6.QtWidgets import QApplication

    from mtkgui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    spec = EXAMPLES[key]
    window = MainWindow()
    try:
        window._begin_yaml_load(str(spec["dir"] / spec["file"]))
        while getattr(window, "_yaml_loading", False):
            app.processEvents()
        page = window.workflow_page
        assert len(page.ict_steps) == spec["rows"]
        assert sum(1 for e in page.ict_enables if e) == spec["enabled"]

        page.set_mode("Virtual")
        page.run_demo()
        words = Counter()
        for row in range(page.ict.rowCount()):
            item = page.ict.item(row, 7)
            if item is not None and item.text():
                words[item.text()] += 1
        assert words.get("Virtual FAIL", 0) == 0, words
        assert words.get("Virtual Error", 0) == 0, words
        assert words.get("Virtual PASS", 0) > 0, words
        daq_done = sum(
            1 for i, step in enumerate(page.ict_steps)
            if step[1] in ("DAQ AI Start", "DAQ AI End")
            and page.ict_enables[i])
        assert daq_done >= 2, page.ict_steps
        assert words.get("Done", 0) == daq_done, words
        assert words.get("Virtual PASS", 0) + words.get(
            "Virtual IGNORE", 0) + words.get("Done", 0) == spec["rows"]
        assert page.result_label.text() == "Virtual PASS"
    finally:
        window.close()