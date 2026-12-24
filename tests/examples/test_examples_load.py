# -*- coding: utf-8 -*-
"""Shared examples stay loadable and stay honest.

Both examples are release 1.0.0 plans produced by
``scripts/build_release_examples.py``; a reader opens them in the GUI and
the numbers quoted in their READMEs must match the file.  These tests fail
when an example drifts (a row re-enabled, a limit-less row losing its
reason, a bucket count changing) so the docs cannot quietly go stale.
"""
from pathlib import Path

import pytest
import yaml

from mtkgui import project_config

REPO = Path(__file__).resolve().parents[2]
ICT_DIR = REPO / "examples" / "ict_96624"
FCT_DIR = REPO / "examples" / "fct_frdm_imx93"
ICT = ICT_DIR / "S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml"
FCT = (FCT_DIR
       / "FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml")

LIMITLESS = ("Power Voltage - VBAT_SENSE",
             "Power Voltage - VCC_OSC_AUXCLKIN",
             "Power Voltage - VDD2_LP5X")
ICT_DESIGN_FILES = ("NET-96624_A.net", "BoM-750-96624.xlsx",
                    "SPF-96624_A.pdf",
                    "94936_X-S32N79-RDB_SPREADSHEET_RevB2.xlsx",
                    "MTK_ICT_96624_revA.xlsx")


@pytest.fixture(scope="module")
def ict_cfg():
    return project_config.load_config(ICT)


@pytest.fixture(scope="module")
def fct_cfg():
    return project_config.load_config(FCT)


def _text(value):
    """A T_TEXT field is emitted as a list of lines."""
    return "\n".join(value) if isinstance(value, list) else str(value or "")


def test_ict_example_exists_and_loads(ict_cfg):
    assert ICT.is_file(), "the ICT example plan is missing"
    assert ict_cfg["plan"]["kind"] == "release"
    assert ict_cfg["plan"]["core_id"] == "96624"


def test_ict_row_count_and_disabled_reasons(ict_cfg):
    cases = ict_cfg["yaml_build"]["ict_test_cases"]
    tests = [c for c in cases if c.get("kind") == "test"]
    # 34 rows = 27 test rows + 7 standard operations
    assert len(cases) == 34
    assert len(tests) == 27
    disabled = [c for c in tests if not c.get("enable", True)]
    assert len(disabled) == 3
    assert {c["name"] for c in disabled} == set(LIMITLESS)
    for case in disabled:
        # a disabled row must say why - never a silent skip
        assert "No limit sourced" in str(case.get("comment") or "")


def test_ict_example_declares_the_psu_setpoints(ict_cfg):
    power_on_off = ict_cfg["yaml_build"]["station_resource"]["power_on_off"]
    psu = power_on_off.get("psu") or {}
    assert float(psu["voltage"]) == pytest.approx(12.0)
    assert float(psu["current_limit"]) == pytest.approx(3.0)


def test_ict_example_carries_twelve_rails(ict_cfg):
    rails = ict_cfg["yaml_build"]["power_rails_up_sequence"]["rails"]
    assert len(rails) == 12
    # the three limit-less rails carry nominal 0.0 - the rails chart draws
    # them flat until a limit is authored, which is visible on purpose
    named = [r for r in rails if float(r.get("nominal_v") or 0.0) > 0.0]
    assert len(named) == 9


def test_ict_example_carries_the_route_a_parse(ict_cfg):
    parsed = ict_cfg["yaml_build"]["parsed_nets"]
    assert len(parsed["power_nets"]) == 82
    assert len(parsed["clock_nets"]) == 20
    assert len(parsed["gnd_nets"]) == 4
    assert len(parsed["other_nets"]) == 2124
    assert parsed.get("gate_ok") is True


def test_ict_example_ships_the_five_design_files(ict_cfg):
    for name in ICT_DESIGN_FILES:
        path = ICT_DIR / name
        assert path.is_file(), path
        assert path.stat().st_size > 0, path
    design = ict_cfg["yaml_build"]["modules"]["design_input"]
    assert design["net_file"] == "NET-96624_A.net"
    assert design["bom_file"] == "BoM-750-96624.xlsx"
    assert design["spf_file"] == "SPF-96624_A.pdf"
    assert design["ict_excel_file"] == \
        "94936_X-S32N79-RDB_SPREADSHEET_RevB2.xlsx"
    assert design["ict_mtk_sheet_file"] == "MTK_ICT_96624_revA.xlsx"


def test_fct_example_exists_and_loads(fct_cfg):
    assert FCT.is_file(), "the FCT example plan is missing"
    assert fct_cfg["plan"]["kind"] == "release"
    assert fct_cfg["plan"]["core_id"] == "96411"


def test_fct_row_count_and_closed_rows(fct_cfg):
    rows = yaml.safe_load(_text(
        fct_cfg["yaml_build"]["modules"]["fct_build"][
            "fct_sequence_cases_yaml"]))
    # the shipped release supersedes the retired rev 1.3.2 plan: 43 rows,
    # every one enabled (the closed FAT rows were trimmed upstream)
    assert len(rows) == 43
    assert all(c.get("enable", True) for c in rows)


def test_fct_sequence_runs_fat_suite_before_wifi_and_bluetooth(fct_cfg):
    """Linux FCT order: load RF drivers -> full FAT suite -> Wi-Fi/BT."""
    rows = yaml.safe_load(_text(
        fct_cfg["yaml_build"]["modules"]["fct_build"][
            "fct_sequence_cases_yaml"]))
    names = [c["name"] for c in rows]
    assert names[:7] == [
        "Power On DUT", "Boot wait for prompt", "Acquire root shell",
        "Kernel check", "Prepare asset dir", "Deploy test assets to DUT",
        "Load RF drivers",
    ]
    fat = names[7:33]
    assert len(fat) == 26 and all(n.startswith("FAT: ") for n in fat)
    assert fat[0] == "FAT: Root privilege"
    assert names[33:40] == [
        "Wi-Fi connect", "Wi-Fi Scan / RSSI (DUT console)",
        "Wi-Fi Ping (Host->AP / DUT->AP / DUT->Host)",
        "Wi-Fi iPerf Throughput (iperf3)", "BT discoverable",
        "Bluetooth RSSI", "BT L2CAP ping",
    ]
    assert names[40:] == ["Pull FAT log", "Cleanup assets",
                          "Power Off DUT"]
    cfg = yaml.safe_load(_text(
        fct_cfg["yaml_build"]["modules"]["fct_build"][
            "fct_test_config_yaml"]))
    cmds = [c["name"] for c in cfg["console"]["test_commands"]]
    assert cmds[4] == "Load RF drivers"
    assert all(n.startswith("FAT: ") for n in cmds[5:29])
    assert cmds[29] == "Wi-Fi connect" and cmds[35] == "BT L2CAP ping"
    assert cmds[-2:] == ["Pull FAT log", "Cleanup assets"]


def test_fct_example_carries_the_overall_flow(fct_cfg):
    lines = _text(
        fct_cfg["yaml_build"]["modules"]["fct_build"]["flow_steps"])
    stages = dict(line.split(": ", 1) for line in lines.splitlines()
                  if line.strip())
    assert list(stages) == ["ICT", "FCT"]
    assert stages == {"ICT": "disabled", "FCT": "enabled"}


def test_fct_example_declares_the_rssi_budget(fct_cfg):
    rows = yaml.safe_load(_text(
        fct_cfg["yaml_build"]["modules"]["fct_build"][
            "fct_sequence_cases_yaml"]))
    rssi = [c for c in rows if c["name"] == "Bluetooth RSSI"]
    assert len(rssi) == 1 and rssi[0].get("enable", True), \
        "the Bluetooth RSSI row must stay enabled"
    # the retired rev 1.3.1 plan budgeted 35 s and rev 1.3.2 used 15 s,
    # which timed out while a scan retried; the shipped example now gives
    # the RSSI row 45 s - assert the value the release carries
    assert int(rssi[0]["timeout_ms"]) == 45000


def test_ict_release_projects_the_34_rows_onto_the_workflow():
    """The saved sequence - not a station-resource re-derivation - feeds
    the run page when the release is loaded in a headless MainWindow."""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from mtkgui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    # MainWindow installs the app-wide theme stylesheet / palette: restore
    # them afterwards so a later layout test measures the same metrics no
    # matter which file pytest runs first.
    stylesheet, palette = app.styleSheet(), app.palette()
    window = MainWindow()
    try:
        window._begin_yaml_load(str(ICT))
        while getattr(window, "_yaml_loading", False):
            app.processEvents()
        page = window.workflow_page
        assert len(page.ict_steps) == 34
        enables = list(page.ict_enables)
        assert sum(1 for enabled in enables if enabled) == 31
        disabled = {step[1] for step, enabled in zip(page.ict_steps, enables)
                    if not enabled}
        assert disabled == set(LIMITLESS)
    finally:
        window.close()
        app.setStyleSheet(stylesheet)
        app.setPalette(palette)


def test_no_legacy_demo_yaml_is_still_shipped():
    """The legacy demo files are gone - a stale copy would be loadable
    but blocked by the release gate."""
    for folder in (ICT_DIR, FCT_DIR):
        names = {path.name for path in folder.glob("*.yaml")}
        assert not any("Demo_v1.0.1" in name or "rev_1.3." in name
                       for name in names), names
