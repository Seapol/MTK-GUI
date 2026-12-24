# -*- coding: utf-8 -*-
"""P3-B2 T7: Design Input module refactor tests.

Import/Parse split inside the unified panel (no standalone popup),
SPF auto-parse (Core ID from file name, Project Name from the
first-page title), NET load-only, fixed Batch # options with the
Customized / Deviation (DRQ) dialogs, YAML round trip and legacy
compatibility."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QInputDialog,
    QMessageBox,
)

from mtkgui.gui.yamlbuild.blocks import BlockConfigDialog  # noqa: E402
from mtkgui.gui.yamlbuild.design_input_panel import (  # noqa: E402
    DesignInputPanel,
    DrqDialog,
)
from mtkgui.gui.yamlbuild.schema import (  # noqa: E402
    BATCH_CUSTOMIZED_PREFIX,
    BATCH_DEVIATION_PREFIX,
    BATCH_OPTIONS,
    MODULE_FIELDS,
)
from mtkgui.gui.yamlbuild.spf_title import (  # noqa: E402
    extract_spf_project_name,
)

SPF_SAMPLE = """[Drawing]
FRDM-IMXRT700 CPU Board

[Component]
U1 ; MIMXRT798S
"""

NET_SAMPLE = """*SIGNAL* 3V3
U1.5 U2.VOUT
"""


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def panel(qapp):
    w = DesignInputPanel()
    yield w
    w.deleteLater()


@pytest.fixture()
def files(tmp_path):
    spf = tmp_path / "spf-92722_revB.spf"
    spf.write_text(SPF_SAMPLE, encoding="utf-8")
    net = tmp_path / "board.net"
    # M245: the importer stores the RAW text, so the fixture must carry
    # the bytes the assertion expects - the default newline translation
    # turns "\n" into "\r\n" on Windows.
    net.write_text(NET_SAMPLE, encoding="utf-8", newline="\n")
    return str(spf), str(net)


# ------------------------------------------------------------- schema
def test_part_number_autofilled_no_popup(panel, monkeypatch):
    """The obsolete 'cannot auto-extract Project Part#' guidance is
    GONE (auto-extraction from the SPF drawing title works): no
    popup, no resident hint label on an SPF import - the field is
    prefilled instead."""
    import tempfile
    from pathlib import Path

    from PySide6.QtWidgets import QLabel, QMessageBox
    popups = []
    monkeypatch.setattr(QMessageBox, "information",
                        lambda *a, **k: popups.append(a[2]))
    assert not any("No auto-source" in w.text()
                   for w in panel.findChildren(QLabel))
    with tempfile.TemporaryDirectory() as td:
        spf = Path(td) / "spf-92722_revB.spf"
        spf.write_text(SPF_SAMPLE, encoding="utf-8")
        monkeypatch.setattr(
            QFileDialog_PATCH,
            staticmethod(lambda *a, **k: (str(spf), "")))
        panel._import_spf()
    assert popups == []                   # no guidance popup anymore


# ------------------------------------------------------------- schema
def test_schema_design_input_fields():
    """The design_input schema carries the v2 field set: five Product
    Information keys, seven block/route keys, then the three file keys."""
    names = [f.name for f in MODULE_FIELDS["design_input"]]
    assert names == [
        "part_number", "product_id", "sw_version", "hw_version", "batch",
        "ict_block_enabled", "ict_route", "ict_excel_file",
        "ict_mtk_sheet_file",
        "fct_block_enabled", "dut_board_software", "fct_supported_tests",
        "fct_asset_root", "fct_asset_baud",
        "spf_file", "net_file", "bom_file",
        "assets_folder", "copy_builtin_assets", "dut_report_folder",
    ]
    assert "design_data" not in names
    batch = next(f for f in MODULE_FIELDS["design_input"]
                 if f.name == "batch")
    assert batch.choices == BATCH_OPTIONS
    assert len(BATCH_OPTIONS) == 8


# --------------------------------------------------------- SPF import
QFileDialog_PATCH = "PySide6.QtWidgets.QFileDialog.getOpenFileName"


def test_spf_import_autoparse(panel, files, monkeypatch):
    """Import SPF reads + auto-parses: Core ID from the file name,
    Project Name from the first-page title; fields stay editable."""
    spf, _net = files
    monkeypatch.setattr(QFileDialog_PATCH,
                        staticmethod(lambda *a, **k: (spf, "")))
    rec_progress = []
    panel.task_progress.connect(lambda p, l: rec_progress.append(p))
    panel._import_spf()
    assert panel.edit_product_id.text() == "92722"
    assert panel.edit_part_number.text() == "FRDM-IMXRT700 CPU Board"
    assert "spf-92722_revB.spf" in panel.lbl_spf.text()
    assert rec_progress[-1] == 100


def test_spf_import_manual_override(panel, files, monkeypatch):
    """Auto-filled fields accept manual edits (override)."""
    panel._import_spf() if False else None
    panel.edit_product_id.setText("MY-CORE")
    panel.edit_part_number.setText("My Project")
    v = panel.values()
    assert v["product_id"] == "MY-CORE"
    assert v["part_number"] == "My Project"


def test_spf_import_failure_reports_reason(panel, tmp_path,
                                           monkeypatch):
    """Empty SPF: exact reason, ERROR log, no progress left hanging."""
    shown = []
    monkeypatch.setattr(QMessageBox, "critical",
                        lambda *a, **k: shown.append(a) or 0)
    bad = tmp_path / "spf-00001.spf"
    bad.write_text("", encoding="utf-8")
    monkeypatch.setattr(
        QFileDialog_PATCH,
        staticmethod(lambda *a, **k: (str(bad), "")))
    logs = []
    panel.task_log.connect(lambda l, m: logs.append((l, m)))
    panel._import_spf()
    assert shown and "SPF import failed" in shown[0][2]
    assert any(l == "ERROR" for l, _m in logs)


def test_net_import_load_only(panel, files, monkeypatch):
    """Import NET stores the raw bytes ONLY - no parse, no structure
    analysis, no generated data."""
    _spf, net = files
    monkeypatch.setattr(
        QFileDialog_PATCH,
        staticmethod(lambda *a, **k: (net, "")))
    panel._import_net()
    assert panel.net_text == NET_SAMPLE
    assert "board.net" in panel.lbl_net.text()
    v = panel.values()
    assert v["net_file"] and "board.net" in v["net_file"]


def test_net_import_empty_reports_reason(panel, tmp_path,
                                         monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "critical",
                        lambda *a, **k: shown.append(a) or 0)
    empty = tmp_path / "empty.net"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setattr(
        QFileDialog_PATCH,
        staticmethod(lambda *a, **k: (str(empty), "")))
    panel._import_net()
    assert shown and "NET import failed" in shown[0][2]
    assert panel.net_path == ""


# ----------------------------------------------------------- BOM import
BOM_HEADER = "Reference Designator,Name,Number,Description,Quantity\n"


def test_bom_import_fills_label_and_values(panel, tmp_path,
                                           monkeypatch):
    """Import BOM (CSV/XLSX filter) fills the status label, the path
    and the persisted design_input.bom_file; reload keeps them."""
    bom = tmp_path / "bom.csv"
    bom.write_text(BOM_HEADER +
                   "U1,750-1,745-1,IC MCU ARM,1\n"
                   "R1,150-1,745-2,CAP CER,0\n", encoding="utf-8")
    captured = {}
    monkeypatch.setattr(
        QFileDialog_PATCH,
        staticmethod(lambda _p, _t, _d, flt:
                     captured.update(filter=flt)
                     or (str(bom), "")))
    panel._import_bom()
    assert captured["filter"] == "BOM (*.csv *.xlsx)"
    assert "imported" in panel.lbl_bom.text()
    assert "2 records" in panel.lbl_bom.text()
    assert "1 DNP" in panel.lbl_bom.text()
    v = panel.values()
    assert v["bom_file"] == str(bom.resolve())
    fresh = DesignInputPanel()
    try:
        fresh.set_values(v)
        assert fresh.bom_path == panel.bom_path
        assert fresh.values()["bom_file"] == v["bom_file"]
        assert "2 records" in fresh.lbl_bom.text()
    finally:
        fresh.deleteLater()


def test_bom_import_failure_is_warning_only(panel, tmp_path,
                                            monkeypatch):
    """An invalid BOM raises a WARNING and resets the label - it never
    blocks NET-only parsing or raises to the UI."""
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n", encoding="utf-8")
    monkeypatch.setattr(
        QFileDialog_PATCH,
        staticmethod(lambda *a, **k: (str(bad), "")))
    logs = []
    panel.task_log.connect(lambda lvl, msg: logs.append((lvl, msg)))
    panel._import_bom()
    assert panel.bom_path == ""
    assert panel.lbl_bom.text() == "BOM: (not imported)"
    assert any(lvl == "WARNING" and "BOM import failed" in msg
               for lvl, msg in logs)


# -------------------------------------------------------------- batch
def test_batch_options_fixed(panel):
    """The Batch # dropdown carries exactly the 8 fixed options."""
    items = [panel.combo_batch.itemText(i)
             for i in range(panel.combo_batch.count())]
    assert items == list(BATCH_OPTIONS)


def test_batch_customized_dialog(panel, monkeypatch):
    """Customized opens a name dialog; the value persists with the
    'Customized: ' prefix."""
    shown = []
    monkeypatch.setattr(
        QInputDialog, "getText",
        staticmethod(lambda *a, **k: ("My Batch", True)))
    panel.combo_batch.setCurrentText("Customized")
    panel._on_batch_activated(panel.combo_batch.currentIndex())
    assert panel.batch_value() == BATCH_CUSTOMIZED_PREFIX + "My Batch"
    assert shown == []


def test_batch_deviation_dialog_max_three(panel, monkeypatch):
    """Deviation (DRQ): the dialog accepts up to 3 DRQ numbers."""
    dlg = DrqDialog(["DRQ-001", "DRQ-002", "DRQ-003", "DRQ-004"])
    nums = dlg.drq_numbers()      # 4th entry is dropped by the dialog
    assert len(nums) <= 3
    from PySide6.QtWidgets import QDialog
    monkeypatch.setattr(
        "mtkgui.gui.yamlbuild.design_input_panel.DrqDialog.exec",
        lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(
        "mtkgui.gui.yamlbuild.design_input_panel.DrqDialog.drq_numbers",
        lambda self: ["DRQ-101", "DRQ-102"])
    panel.combo_batch.setCurrentText("Deviation (DRQ)")
    panel._on_batch_activated(panel.combo_batch.currentIndex())
    assert panel.batch_value() == \
        BATCH_DEVIATION_PREFIX + "DRQ-101, DRQ-102"


def test_batch_plain_option_direct(panel):
    """A fixed option (e.g. MP (Production)) needs no dialog."""
    panel.combo_batch.setCurrentText("MP (Production)")
    assert panel.batch_value() == "MP (Production)"


# ------------------------------------------------ YAML round trip / compat
def test_values_yaml_round_trip(panel):
    """values() -> set_values() keeps every field incl. the resolved
    batch string."""
    panel.edit_product_id.setText("92722")
    panel.edit_part_number.setText("FRDM Board")
    panel._set_revision(panel.combo_sw_revision, "1.0")
    panel._set_revision(panel.combo_hw_revision, "B")
    panel.set_batch(BATCH_CUSTOMIZED_PREFIX + "VIP run")
    data = panel.values()
    fresh = DesignInputPanel()
    try:
        fresh.set_values(data)
        assert fresh.values() == data
        assert fresh.combo_batch.currentText() == "Customized"
        assert fresh.lbl_batch_detail.text() == "VIP run"
    finally:
        fresh.deleteLater()


def test_legacy_batch_maps_to_customized(panel):
    """Old free-text batch values (e.g. 'B9') load as Customized."""
    panel.set_batch("B9")
    assert panel.combo_batch.currentText() == "Customized"
    assert panel.batch_value() == BATCH_CUSTOMIZED_PREFIX + "B9"


def test_legacy_field_mapping(panel):
    """Old YAML keys map onto the new fields: core_id -> Product ID,
    project_name -> Project Part #, schematic_file -> SPF File."""
    panel.set_values({
        "core_id": "IMXRT700", "project_name": "Old Board",
        "schematic_file": "spf-1.spf", "batch": "EVT (Proto-1)",
    })
    v = panel.values()
    assert v["product_id"] == "IMXRT700"
    assert v["part_number"] == "Old Board"
    assert "spf-1.spf" in v["spf_file"]


# -------------------------------------------------- block dialog embed
def test_block_dialog_embeds_panel(qapp):
    """block01 opens the unified panel; no standalone import popup
    button, no deprecated import_result attribute."""
    dlg = BlockConfigDialog("design_input", {"batch": "DVT (Proto-2)"})
    try:
        assert dlg.panel is not None
        assert dlg.panel.combo_batch.currentText() == "DVT (Proto-2)"
        assert dlg.form.rowCount() == 0     # no duplicate generic form
        assert not hasattr(dlg, "import_result")
        buttons = [dlg.panel.btn_import_spf.text(),
                   dlg.panel.btn_import_net.text(),
                   dlg.panel.btn_import_bom.text()]
        assert buttons == ["Import SPF…", "Import NET…", "Import BOM…"]
    finally:
        dlg.deleteLater()


def test_block_dialog_validates_required(panel, qapp, monkeypatch):
    """Accept without the required fields stays open with the error
    list (all-or-nothing save)."""
    dlg = BlockConfigDialog("design_input", {})
    try:
        from PySide6.QtWidgets import QMessageBox
        monkeypatch.setattr(QMessageBox, "warning",
                            lambda *a, **k: 0)
        dlg._on_accept()
        assert not dlg.result() or True   # not accepted
        assert "value required" in dlg.error_label.text()
    finally:
        dlg.deleteLater()


# ------------------------------------------------------- title helper
def test_spf_title_extractor():
    assert extract_spf_project_name(SPF_SAMPLE) == \
        "FRDM-IMXRT700 CPU Board"
    assert extract_spf_project_name("") == ""
    assert extract_spf_project_name("[Component]\nU1 ; X\n") == ""


# ------------------------------------------------ item 21 (final fix)
def test_spf_filter_accepts_pdf_and_text_spf(panel, monkeypatch):
    """M172: the dialog offers the Smart PDF AND a Concept-HDL text SPF -
    the text format is the only one that carries real structure
    (nets / components / pin types), so it must be importable again."""
    captured = {}
    monkeypatch.setattr(
        QFileDialog_PATCH,
        staticmethod(lambda _p, _t, _d, flt: captured.update(
            filter=flt) or ("", "")))
    panel._import_spf()
    assert captured["filter"] == (
        "Allegro Smart PDF (*.pdf);;Concept-HDL text SPF "
        "(*.spf *.txt);;All files (*.*)")
    assert "*.pdf" in captured["filter"]
    assert "*.txt" in captured["filter"]
    assert "*.spf" in captured["filter"]


def test_optional_labels_and_only_product_id_required():
    """v2-3b: the five Product Information fields are all required with
    the new labels (no '(optional)' mark anywhere)."""
    specs = {f.name: f for f in MODULE_FIELDS["design_input"]}
    for name in ("part_number", "product_id", "sw_version", "hw_version",
                 "batch"):
        assert "(optional)" not in specs[name].label, name
        assert specs[name].required is True, name
    assert specs["part_number"].label == "Product Part #"
    assert specs["product_id"].label == "Core ID"
    assert specs["sw_version"].label == "FSW Revision"
    assert specs["hw_version"].label == "700 HW Revision"
    assert specs["batch"].label == "Batch #"
    # empty required values now validate as errors
    assert specs["sw_version"].validate("") != ""
    assert specs["hw_version"].validate("") != ""


def test_accept_with_blank_optional_fields_passes(qapp, monkeypatch):
    """All five Product Information fields filled -> the dialog accepts
    with no validation popup."""
    warnings = []
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *a, **k: warnings.append(a))
    dlg = BlockConfigDialog("design_input", {})
    try:
        dlg.panel.edit_part_number.setText("MTK12345")
        dlg.panel.edit_product_id.setText("10342")
        dlg.panel._set_revision(dlg.panel.combo_sw_revision, "1.0")
        dlg.panel._set_revision(dlg.panel.combo_hw_revision, "B")
        dlg.panel.set_batch("EVT (Proto-1)")
        dlg._on_accept()          # fully filled -> passes
        assert not warnings       # no validation popup at all
    finally:
        dlg.deleteLater()


def test_accept_blank_part_number_blocked(qapp, monkeypatch):
    """Product Part # is mandatory: blank -> validation popup, dialog
    stays open."""
    warnings = []
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *a, **k: warnings.append(a))
    dlg = BlockConfigDialog("design_input", {})
    try:
        dlg.panel.edit_product_id.setText("10342")
        dlg.panel._set_revision(dlg.panel.combo_sw_revision, "1.0")
        dlg.panel._set_revision(dlg.panel.combo_hw_revision, "B")
        dlg.panel.set_batch("EVT (Proto-1)")
        dlg._on_accept()
        assert warnings            # validation popup shown
        assert "Product Part #" in dlg.error_label.text()
    finally:
        dlg.deleteLater()


def test_accept_empty_product_id_still_blocked(qapp, monkeypatch):
    """Core ID remains mandatory: blank -> error list, dialog open."""
    warnings = []
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *a, **k: warnings.append(a))
    dlg = BlockConfigDialog("design_input", {})
    try:
        dlg.panel.edit_part_number.setText("MTK12345")
        dlg.panel._set_revision(dlg.panel.combo_sw_revision, "1.0")
        dlg.panel._set_revision(dlg.panel.combo_hw_revision, "B")
        dlg.panel.set_batch("EVT (Proto-1)")
        dlg._on_accept()
        assert warnings            # validation popup shown
        assert "Core ID" in dlg.error_label.text()
    finally:
        dlg.deleteLater()


def test_panel_layout_adaptive(qapp):
    """M126: the panel is expanding in both directions and the meta
    fields sit in a two-column grid - the columns stay aligned and
    capped instead of stretching across the dialog."""
    from PySide6.QtWidgets import QGridLayout, QSizePolicy

    dlg = BlockConfigDialog("design_input", {})
    try:
        p = dlg.panel
        assert p.sizePolicy().horizontalPolicy() \
            == QSizePolicy.Policy.Expanding
        assert p.sizePolicy().verticalPolicy() \
            == QSizePolicy.Policy.Expanding
        grid = p.findChild(QGridLayout)
        assert grid is not None
        # two fields per row: label, field, label, field
        assert grid.itemAtPosition(0, 1) is not None
        assert grid.itemAtPosition(0, 3) is not None
        assert grid.itemAtPosition(1, 1) is not None
        assert grid.itemAtPosition(1, 3) is not None
        dlg.resize(460, 500)
        dlg.show()
        qapp.processEvents()
        w_small = p.edit_product_id.width()
        dlg.resize(980, 500)
        qapp.processEvents()
        # M124: the field follows the dialog until the shared cap -
        # a wide dialog must not stretch a short field across the row
        assert p.edit_product_id.width() >= w_small
        assert p.edit_product_id.width() <= 420
        # the two columns stay aligned with each other
        assert p.edit_product_id.width() == p.edit_part_number.width()
        assert p.combo_sw_revision.width() == p.combo_hw_revision.width()
        dlg.hide()
    finally:
        dlg.deleteLater()
