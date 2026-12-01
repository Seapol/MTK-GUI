# -*- coding: utf-8 -*-
"""M182: one ICT sequence source - Load current yaml and node 05 agree.

The in-session node 05 (Build ICT) writes the M179 prompt rows and the
clock test point; ``Load current yaml`` must rebuild through the SAME
node-05 v2 generator (not the legacy builder), so the prompt rows and
``Clock Hz - <net> (TP_C2)`` survive.  The legacy builder stays only as
the fallback for a project that carries no node-04 equipment config.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild import power_paths  # noqa: E402
from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    ClockRow,
    EquipmentConfig,
    PowerRow,
    RailRow,
)
from mtkgui.gui.yamlbuild.ict_sequence import (  # noqa: E402
    canonical_ict_sequence,
    daq_ai_rail_count,
)
from mtkgui.gui.yamlbuild.ict_sequence_v2_panel import (  # noqa: E402
    BuildIctSequencePanel,
)
from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402
from mtkgui.main_window import MainWindow  # noqa: E402

MainWindow.__test__ = False

POWER_NET = "3V3"
CLOCK_NET = "DMIC_CLK"
CLOCK_TP = "TP_C2"
CLOCK_ROW_NAME = f"Clock Hz - {CLOCK_NET} ({CLOCK_TP})"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _sandbox_cwd(tmp_path, monkeypatch):
    """Load current yaml auto-saves the project into the WORK dir -
    redirect the cwd so the tests never write into the repository."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "mtkgui.main_window.ask_product_information",
        lambda parent, product: {"part_number": "P-TEST", "core_id": "",
                                 "batch": "freebatch"})


@pytest.fixture()
def window(qapp):
    w = MainWindow(role="Supervisor", mode="Real", fixture="ATE")
    yield w
    w.close()
    w.deleteLater()


def _equipment_config() -> EquipmentConfig:
    """A PSU-source node-04 config (the default prompt + one clock row
    that carries its test point ``TP_C2``)."""
    config = EquipmentConfig()          # source = "psu", prompt_on default
    config.power_rows = [
        PowerRow(net=POWER_NET, tp="U1.5", nominal_v=3.3,
                 min_v=3.297, max_v=3.303, channel="daqm908a_1:1"),
    ]
    config.clock_rows = [
        ClockRow(net=CLOCK_NET, tp=CLOCK_TP, nominal_hz=3072000.0,
                 ppm=50.0, resource="u2355a:counter"),
    ]
    config.rails.rows = [
        RailRow(rail=POWER_NET, nominal_v=3.3,
                ai_channel="U2355A AI01", order=1),
    ]
    return config


def _make_ready(window) -> None:
    """Parsed nets + full allocation + a node-04 equipment config so
    Load current yaml is ICT-ready AND routes through node 05."""
    window.workflow_page.set_overall_en([True, False])
    model = window.yaml_build_page.model
    model.enable_all()
    model.imported["testable_nets"] = {
        POWER_NET: {"category": "Power", "members": ["U1.5"]},
        CLOCK_NET: {"category": "Clock", "members": ["U1.10"]},
    }
    model.set_channel_allocation({
        "power": [{"net": POWER_NET, "impedance": "DAQM908A #1 CH101",
                   "power_rails": "U2355A AI01",
                   "voltage": "DAQM908A #1 CH101"}],
        "clock": [{"net": CLOCK_NET, "se_clock_hz": "U2355A CTR0"}],
        "gpio": [],
    })
    model.set_equipment_config(_equipment_config())
    window.yaml_build_page.channel_alloc.refresh_from_model()


def test_load_current_yaml_keeps_the_node05_prompt_rows(window):
    """A PSU-source model with the default prompt -> Load current yaml
    keeps the node-05 ``MessageGoStop`` rows (the legacy builder had
    none)."""
    _make_ready(window)
    window._load_current_yaml()
    names = [s[1] for s in window.workflow_page.ict_steps]
    assert any(name.startswith("MessageGoStop") for name in names)


def test_load_current_yaml_keeps_the_clock_test_point(window):
    """The clock row reads back with its counter routing token, not the
    bare ``Clock Hz - <net>`` name (the test point must survive)."""
    _make_ready(window)
    window._load_current_yaml()
    names = [s[1] for s in window.workflow_page.ict_steps]
    assert CLOCK_ROW_NAME in names
    assert f"Clock Hz - {CLOCK_NET}" not in names


def test_load_and_node05_agree_row_for_row(window):
    """Build the same project twice - once through the Build ICT panel
    (``generate`` + ``engine_cases``), once through Load current yaml -
    and compare ``[(kind, name)]`` element by element."""
    _make_ready(window)
    cfg = window.yaml_build_page.model.get_equipment_config()

    panel = BuildIctSequencePanel()
    try:
        panel.generate(
            [r.net for r in cfg.power_rows],
            [r.net for r in cfg.clock_rows],
            rails_enabled=bool(cfg.rails.rows),
            fixture_type=cfg.fixture.type,
            instruments=[k for k, on in cfg.instruments.items() if on],
            power=power_paths.ict_power(cfg))
        panel_cases = [(c["kind"], c["name"])
                       for c in panel.engine_cases(cfg)]
    finally:
        panel.deleteLater()

    window._load_current_yaml()
    loaded = [(s[0], s[1]) for s in window.workflow_page.ict_steps]
    assert loaded == panel_cases


def test_legacy_fallback_when_the_project_has_no_equipment_config(window):
    """No node-04 equipment config -> the legacy canonical builder stays
    (no ``MessageGoStop``, byte-identical to ``canonical_ict_sequence``)."""
    model = YamlBuildModel()
    model.imported["testable_nets"] = {
        POWER_NET: {"category": "Power", "members": ["U1.5"]},
        CLOCK_NET: {"category": "Clock", "members": ["U1.10"]},
    }
    model.set_channel_allocation({
        "power": [{"net": POWER_NET, "impedance": "DAQM908A #1 CH101",
                   "power_rails": "U2355A AI01",
                   "voltage": "DAQM908A #1 CH101"}],
        "clock": [{"net": CLOCK_NET, "se_clock_hz": "U2355A CTR0"}],
        "gpio": [],
    })
    expected = canonical_ict_sequence(
        model.imported.get("testable_nets") or {}, [],
        daq_ai_rail_count(model.channel_allocation),
        allocation=model.channel_allocation)
    rows = window._ict_rows_from_model(model, [])
    assert rows == expected
    assert not any(name.startswith("MessageGoStop")
                   for _kind, name, *_rest in rows)
