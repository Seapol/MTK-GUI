# -*- coding: utf-8 -*-
"""M255: Node 06 single source, readable parameter hints and clean layout."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QGroupBox,
    QLineEdit,
    QPlainTextEdit,
)

from mtkgui.engine.step_types import (  # noqa: E402
    FCT_CATEGORY_ORDER,
    FCT_STEP_CATEGORIES,
)
from mtkgui.gui.yamlbuild.fct_build import (  # noqa: E402
    FctSequence,
    default_fct_step,
)
from mtkgui.gui.yamlbuild.fct_sequence_v2_panel import (  # noqa: E402
    BuildFctSequencePanel,
)
from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
FCT_EXAMPLE = (
    REPO / "examples" / "fct_frdm_imx93"
    / "FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml"
)


@pytest.fixture()
def qapp():
    return QApplication.instance() or QApplication([])


def _release_model() -> YamlBuildModel:
    model = YamlBuildModel()
    data = yaml.safe_load(FCT_EXAMPLE.read_text(encoding="utf-8"))
    assert model.apply_yaml_dict(data) == []
    return model


def test_release_plan_hydrates_node06_without_duplicate_power_rows(qapp):
    model = _release_model()
    assert len(model.get_fct_test_cases()) == 43
    wizard = YamlBuildWizard(model)
    try:
        wizard.goto("build_fct")
        panel = wizard._panels["build_fct"]
        names = [step.name for step in panel.sequence().steps]
        assert len(names) == 43
        assert names[0] == "Power On DUT"
        assert names[-1] == "Power Off DUT"
        assert names.count("Power On DUT") == 1
        assert names.count("Power Off DUT") == 1
        assert not hasattr(panel, "btn_advanced")
        # re-entering must not append a second pair
        wizard.goto("build_fct")
        assert len(panel.sequence().steps) == 43
    finally:
        wizard.deleteLater()


def test_v2_edit_writes_back_to_fct_sequence_cases_param(qapp):
    model = _release_model()
    wizard = YamlBuildWizard(model)
    try:
        wizard.goto("build_fct")
        panel = wizard._panels["build_fct"]
        panel.table.setCurrentCell(1, 0)
        panel.edit_name.setText("Edited boot step")
        cases = model.get_fct_test_cases()
        assert len(cases) == 43
        assert cases[1]["name"] == "Edited boot step"
        raw = model.get_params("fct_build")["fct_sequence_cases_yaml"]
        saved = yaml.safe_load(raw)
        assert len(saved) == 43
        assert saved[1]["name"] == "Edited boot step"
    finally:
        wizard.deleteLater()


def _visible_inputs(panel: BuildFctSequencePanel) -> list:
    editor = panel._editor_group
    out = []
    for cls in (QLineEdit, QPlainTextEdit, QComboBox,
                QDoubleSpinBox, QCheckBox):
        for widget in editor.findChildren(cls):
            if widget is panel.edit_raw:
                continue
            if isinstance(widget.parentWidget(), QDoubleSpinBox):
                continue
            if widget.isVisibleTo(panel):
                out.append(widget)
    return out


def test_all_27_fct_subtypes_have_hints_and_no_overlap(qapp):
    panel = BuildFctSequencePanel()
    panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    panel.show()
    try:
        checked = 0
        for width, height in ((1000, 720), (1500, 950), (1900, 1080)):
            panel.resize(width, height)
            for category in FCT_CATEGORY_ORDER:
                for sub_type in FCT_STEP_CATEGORIES[category]:
                    step = default_fct_step(category, sub_type)
                    panel.set_sequence(FctSequence(name="FCT", steps=[step]))
                    panel.table.setCurrentCell(0, 0)
                    for _ in range(3):
                        qapp.processEvents()
                    editor = panel._editor_group
                    assert editor.height() >= editor.sizeHint().height() - 2, (
                        width, category, sub_type, editor.height(),
                        editor.sizeHint().height())
                    page = panel.stack.currentWidget()
                    boxes = [box for box in page.findChildren(QGroupBox)
                             if box.isVisibleTo(panel)]
                    for i, first in enumerate(boxes):
                        assert first.height() >= first.sizeHint().height() - 2, (
                            category, sub_type, first.title(),
                            first.height(), first.sizeHint().height())
                        for second in boxes[i + 1:]:
                            assert not first.geometry().intersects(
                                second.geometry()), (
                                category, sub_type,
                                first.title(), second.title())
                    for widget in _visible_inputs(panel):
                        tip = widget.toolTip().strip()
                        assert tip, (
                            category, sub_type, type(widget).__name__,
                            getattr(widget, "objectName", lambda: "")())
                        if isinstance(widget, (QLineEdit, QPlainTextEdit)):
                            assert widget.placeholderText().strip(), (
                                category, sub_type, type(widget).__name__)
                        if isinstance(widget, QLineEdit):
                            if widget is panel.edit_channel.lineEdit():
                                continue
                            assert widget.width() == widget.minimumWidth() \
                                or widget.width() >= 160, (
                                category, sub_type, widget.width())
                    checked += 1
        assert checked == 27 * 3
    finally:
        panel.deleteLater()


def test_authored_power_rows_are_not_duplicated_by_node04(qapp):
    panel = BuildFctSequencePanel()
    try:
        sequence = FctSequence(name="FCT", steps=[
            default_fct_step("Operation", "power_on"),
            default_fct_step("Console", "serial"),
            default_fct_step("Operation", "power_off"),
        ])
        panel.set_sequence(sequence)
        from mtkgui.gui.yamlbuild.station_resource import StationResource
        from mtkgui.gui.yamlbuild import power_paths
        station = StationResource()          # default source = PSU
        panel.insert_power_steps(power_paths.fct_head_steps(station),
                                 power_paths.fct_tail_steps(station))
        names = [step.name for step in panel.sequence().steps]
        assert len(names) == 3
        assert names.count("Power On DUT") == 1
        assert names.count("Power Off DUT") == 1
    finally:
        panel.deleteLater()


def test_editor_fits_minimum_dialog_and_roundtrips_hints(qapp):
    """At the 1000x720 dialog minimum the right pane never clips."""
    from PySide6.QtWidgets import QScrollArea
    model = _release_model()
    wizard = YamlBuildWizard(model)
    real_exec = QDialog.exec

    def fake_exec(dlg):
        try:
            dlg.resize(1000, 720)
            dlg.show()
            qapp.processEvents()
            panel = dlg.findChild(BuildFctSequencePanel)
            for _ in range(3):
                qapp.processEvents()
            right = panel._right_body.parentWidget().parentWidget()
            assert isinstance(right, QScrollArea)
            for row in (1, 10, 40):
                panel.table.selectRow(row)
                for _ in range(3):
                    qapp.processEvents()
                assert panel._editor_group.width() <= right.viewport().width(), row
                page = panel.stack.currentWidget()
                for widget in _visible_inputs(panel):
                    right_edge = widget.mapTo(
                        panel._editor_group, widget.rect().topRight()).x()
                    assert right_edge <= panel._editor_group.width() + 1, (
                        row, type(widget).__name__, right_edge)
                assert page.width() <= panel.stack.width() + 1
            # Boot wait sends \\r (Enter): shown visibly, written back as CR.
            panel.table.selectRow(1)
            qapp.processEvents()
            send_box = panel._phase_widgets["ser"]["send_text"]
            assert send_box.text() == "\\r"
            panel.edit_name.setText("Boot wait edited")
            assert panel.sequence().steps[1].params["send"] == "\r"
            # iPerf JSON is a multi-line editor and writes back to its key.
            iperf_row = next(
                i for i, step in enumerate(panel.sequence().steps)
                if step.name == "Wi-Fi iPerf Throughput (iperf3)")
            panel.table.selectRow(iperf_row)
            qapp.processEvents()
            wifi_box = panel.edit_rf_wifi
            assert "iperf3" in wifi_box.toPlainText()
            assert wifi_box.toolTip().strip()
            wifi_box.setPlainText('{"min_mbps": 50, "duration": 20}')
            saved = panel.sequence().steps[iperf_row].params["fct_wifi_iperf"]
            assert saved["min_mbps"] == 50
            assert saved["duration"] == 20
        finally:
            dlg.reject()
        return 0

    QDialog.exec = fake_exec
    try:
        wizard._open_step_dialog("build_fct")
    finally:
        QDialog.exec = real_exec
        wizard.deleteLater()