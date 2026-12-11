# -*- coding: utf-8 -*-
"""M180: a clock net without a derivable nominal is visibly flagged."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.station_resource import (  # noqa: E402
    ClockRow,
    StationResource,
    validate,
)
from mtkgui.gui.yamlbuild.station_panel import (  # noqa: E402
    StationResourcePanel,
)

TBD_TOOLTIP = "nominal not derivable from the net name - type the value"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _panel() -> StationResourcePanel:
    panel = StationResourcePanel()
    panel.apply_parsed_nets({
        "route": "excel", "gate_ok": True,
        "power_nets": [], "clock_nets": ["DMIC_CLK"],
        "net_details": {"DMIC_CLK": {"test_point": "TP1.1"}},
    })
    return panel


def test_a_clock_net_without_a_number_is_flaggable(qapp):
    panel = _panel()
    try:
        row = panel._config.clock_rows[0]
        assert row.net == "DMIC_CLK"
        assert row.nominal_hz == 0
        assert row.not_tested is False
        # the data cells carry the warning background (the last
        # column is the Not-tested checkbox widget, not an item)
        for col in range(3):
            item = panel.clock_table.item(0, col)
            assert item.background().color().name() == "#fef3c7", col
        nominal = panel.clock_table.item(0, 2)
        assert nominal.toolTip() == TBD_TOOLTIP
        # and the footer names the net the operator must fill in
        assert "type a nominal for: DMIC_CLK" in \
            panel.lbl_clock_footer.text()
    finally:
        panel.deleteLater()


def test_typing_a_nominal_derives_the_resource_only(qapp):
    panel = _panel()
    try:
        row = panel._config.clock_rows[0]
        panel.clock_table.item(0, 2).setText("12.288")
        assert row.nominal_hz == pytest.approx(12_288.0)
        # node 04 owns no clock window; node 05 owns it
        assert not hasattr(row, "ppm")
        assert not hasattr(row, "min_hz")
        assert not hasattr(row, "max_hz")
        assert row.resource == "daqm907a:totalizer"
        # the warning paint is gone once the row carries a nominal
        for col in range(3):
            item = panel.clock_table.item(0, col)
            assert item.background().style() == Qt.BrushStyle.NoBrush, col
        assert panel.clock_table.item(0, 2).toolTip() == ""
        assert "DMIC_CLK" not in panel._tbd_clock
    finally:
        panel.deleteLater()


def test_validate_allows_a_missing_nominal(qapp):
    """M201: a missing nominal is a weak signal, not a lock gate; the row
    reads PASS once the measurement succeeds (no TBD)."""
    config = StationResource(check_run=True)
    config.clock_rows = [ClockRow(net="DMIC_CLK")]
    ok, message = validate(config)
    assert ok is True
    assert message == ""
