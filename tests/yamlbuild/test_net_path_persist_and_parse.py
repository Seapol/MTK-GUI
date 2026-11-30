# -*- coding: utf-8 -*-
"""Node 01 -> node 02: the imported NET file must parse.

Regression (user report): SPF / NET / BOM were imported and node 01
locked, yet ``Parse nets`` reported

    no nets found (detected format: unknown; first line: '')
    File: .../NET-96317_A.net (NET-96317_A.net)

Two causes, both pinned here:

* ``DesignInputPanel.values()`` persisted ``_rel_path()`` - the DISPLAY
  caption ``"<relpath> (<file name>)"`` - into ``spf_file`` /
  ``net_file``.  The caption is not a path, so the parse opened nothing.
* the tolerant reader turns an unreadable path into empty text, so the
  real cause (file not found) surfaced as "no nets found".
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QFileDialog,
    QMessageBox,
)

from mtkgui.gui.yamlbuild.design_input_panel import (  # noqa: E402
    DesignInputPanel,
    stored_file_path,
)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

#: an Allegro Report net export (the format of the user's real NET file)
REPORT_NET = """Allegro Report
C:/Work/5-Project/98_FRDM-RT700/2-pcb/FabOutput/LAY-96317_A.brd
Thu Apr 09 17:21:38 2026

Net Name,Net Pins
VDD_3V3,C1.1 TP1.1 U1.1
CLK_24M,U1.2 TP2.1
SOC_RST0,U1.3 TP3.1
"""


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _net_file(tmp_path):
    path = tmp_path / "NET-96317_A.net"
    path.write_text(REPORT_NET, encoding="utf-8")
    return path


# ------------------------------------------------------- persisted value
def test_import_net_persists_a_usable_path(qapp, tmp_path, monkeypatch):
    """``values()['net_file']`` is a real path, never the display caption."""
    path = _net_file(tmp_path)
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName",
        staticmethod(lambda *a, **k: (str(path), "")))
    panel = DesignInputPanel()
    try:
        panel._import_net()
        stored = panel.values()["net_file"]
        assert " (" not in stored, stored
        assert stored == str(path)
        assert path.is_file()
        # and the caption still shows the file name for the operator
        assert path.name in panel.lbl_net.text()
    finally:
        panel.deleteLater()


def test_import_spf_persists_a_usable_path(qapp, tmp_path, monkeypatch):
    """SPF goes through the same persistable-path rule (it only fed the
    label, but a caption in the YAML is still a broken reference)."""
    spf = tmp_path / "SPF-96317_a.spf"
    spf.write_text("[Document]\nTITLE FRDM-IMXRT700\n", encoding="utf-8")
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName",
        staticmethod(lambda *a, **k: (str(spf), "")))
    panel = DesignInputPanel()
    try:
        panel._import_spf()
        stored = panel.values()["spf_file"]
        assert " (" not in stored, stored
        assert stored == str(spf)
    finally:
        panel.deleteLater()


# ------------------------------------------------------- legacy healing
def test_legacy_caption_is_healed_on_load(qapp, tmp_path):
    """A project saved by an older build (caption in the YAML) reloads
    with the real path instead of the caption."""
    path = _net_file(tmp_path)
    caption = f"{path} ({path.name})"
    panel = DesignInputPanel()
    try:
        panel.set_values({"net_file": caption,
                          "spf_file": caption})
        assert panel.net_path == str(path)
        assert panel.spf_path == str(path)
        assert " (" not in panel.values()["net_file"]
    finally:
        panel.deleteLater()


def test_a_real_parenthetical_in_a_name_is_not_stripped():
    """Only the caption form is healed - a file legitimately called
    ``board (v2).net`` keeps its name."""
    assert stored_file_path("/x/board (v2).net") == "/x/board (v2).net"
    assert stored_file_path("board.net (board.net)") == "board.net"


# ------------------------------------------------------------ end-to-end
def _seed(wizard, net_value):
    wizard.model.set_params("design_input", {
        "ict_route": "files",
        "net_file": net_value,
        "product_id": "96317",
        "part_number": "FRDM-IMXRT700",
    })


def test_parse_reads_the_imported_file(qapp, tmp_path):
    """The imported NET file fills both tables (live panel path)."""
    path = _net_file(tmp_path)
    wizard = YamlBuildWizard()
    try:
        wizard.goto("design_input")
        design = wizard._panels["design_input"]
        design.net_path = str(path)
        wizard.goto("parse_ict")
        panel = wizard._panels["parse_ict"]
        panel.btn_parse.click()
        assert panel.state().rows, panel.lbl_summary.text()
        assert not panel.lbl_summary.text().startswith("Parse failed")
    finally:
        wizard.deleteLater()


def test_parse_heals_a_legacy_saved_caption(qapp, tmp_path):
    """A project whose ``net_file`` still carries the old caption still
    parses (no re-import required)."""
    path = _net_file(tmp_path)
    wizard = YamlBuildWizard()
    try:
        _seed(wizard, f"{path} ({path.name})")
        wizard.goto("parse_ict")
        panel = wizard._panels["parse_ict"]
        panel.btn_parse.click()
        assert panel.state().rows, panel.lbl_summary.text()
    finally:
        wizard.deleteLater()


def test_missing_net_file_names_the_missing_path(qapp, tmp_path,
                                                 monkeypatch):
    """A moved / deleted file reports "does not exist", not a misleading
    "no nets found"."""
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *a, **k: warnings.append(str(a[2])) or 0)
    missing = tmp_path / "gone.net"
    wizard = YamlBuildWizard()
    try:
        _seed(wizard, str(missing))
        wizard.goto("parse_ict")
        panel = wizard._panels["parse_ict"]
        panel.btn_parse.click()
        assert warnings, "a missing file must not look like a dead button"
        assert "does not exist" in warnings[0]
        assert "gone.net" in warnings[0]
        assert "no nets found" not in warnings[0]
        assert panel.lbl_summary.text().startswith("Parse failed")
    finally:
        wizard.deleteLater()
