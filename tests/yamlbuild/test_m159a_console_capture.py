# -*- coding: utf-8 -*-
"""M159a: console Annotate toggle + the application capture buffer.

The console stays a pure log while Annotate is OFF.  While ON, a TX
selection becomes the step's command, RX selections become expected
pass / fail keywords, and Generate step drafts one FctStep into the
shared CaptureBuffer (never into the project YAML).
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.engine.step_types import CATEGORY_CONSOLE  # noqa: E402
from mtkgui.gui.yamlbuild.fct_build import FctStep  # noqa: E402
from mtkgui.gui.yamlbuild.fct_capture import CaptureBuffer  # noqa: E402
from mtkgui.widgets.console_widget import ConsoleWidget  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def console():
    widget = ConsoleWidget("dut", "DUT", "dut.log")
    yield widget
    widget.hide()
    widget.deleteLater()
    QApplication.processEvents()


def _select(console, needle):
    """Select the first occurrence of `needle` in the console view."""
    cursor = console.view.document().find(needle)
    assert not cursor.isNull(), f"{needle!r} not found in the console"
    console.view.setTextCursor(cursor)


def test_annotate_off_keeps_console_behaviour(console):
    console.append_rx("dut", b"login: root\n")
    console.append_message("TX", "uname -a", color="#ffcc00")
    # renderer untouched: both lines are in the log
    text = console.view.toPlainText()
    assert "login: root" in text
    assert "uname -a" in text
    # OFF by default: no toolbar Generate; the right-click hint explains
    # how to start, and nothing is annotatable
    assert console.btn_annotate.isChecked() is False
    assert not hasattr(console, "btn_generate")
    assert "right-click" in console.lbl_capture_hint.text().lower()
    _select(console, "login:")
    assert console.annotate_selection("expect_pass") is False
    assert console.annotations() == []


def test_rx_selection_marks_expected_pass_and_fail(console):
    console.append_rx("dut", b"login: root\nBT_READY\n")
    console.btn_annotate.setChecked(True)
    _select(console, "login:")
    assert console.selection_kind() == "rx"
    assert console.annotate_selection("expect_pass") is True
    _select(console, "BT_READY")
    assert console.annotate_selection("expect_fail") is True
    assert [(a.text, a.kind) for a in console.annotations()] == [
        ("login:", "expect_pass"), ("BT_READY", "expect_fail")]
    assert all(a.channel == "dut" for a in console.annotations())


def test_tx_selection_is_a_command(console):
    console.append_message("TX", "uname -a", color="#ffcc00")
    console.btn_annotate.setChecked(True)
    _select(console, "uname -a")
    assert console.selection_kind() == "command"
    # a TX line can never become a keyword
    assert console.annotate_selection("expect_pass") is False
    assert console.annotate_selection("command") is True
    assert console.annotations()[0].kind == "command"


def test_record_mode_generate_splits_every_tx(console):
    console.append_rx("dut", b"boot ok\n")
    console.append_message("TX", "uname -a", color="#ffcc00")
    console.append_rx("dut", b"Linux 6.6\npanic\n")
    console.append_message("TX", "hciconfig", color="#ffcc00")
    console.append_rx("dut", b"HCI ready\n")
    console.btn_record.setChecked(True)
    assert "Generate N steps" in console.lbl_capture_hint.text()

    _select(console, "boot ok")
    assert console.annotate_selection("expect_pass") is True
    _select(console, "uname -a")
    assert console.annotate_selection("command") is True
    _select(console, "Linux")
    assert console.annotate_selection("expect_pass") is True
    _select(console, "panic")
    assert console.annotate_selection("expect_fail") is True
    _select(console, "hciconfig")
    assert console.annotate_selection("command") is True
    _select(console, "HCI ready")
    assert console.annotate_selection("expect_pass") is True

    buffer = CaptureBuffer()
    console.set_capture_buffer(buffer)
    console._generate_step()
    steps = buffer.steps()
    assert [s.command for s in steps] == ["", "uname -a", "hciconfig"]
    assert steps[0].expect_pass == ["boot ok"]
    assert steps[1].expect_pass == ["Linux"] and steps[1].expect_fail == ["panic"]
    assert steps[2].expect_pass == ["HCI ready"]
    assert console.annotations() == []


def test_generate_step_appends_to_the_buffer_only(console):
    console.append_rx("dut", b"login: root\n")
    console.append_message("TX", "uname -a", color="#ffcc00")
    console.btn_annotate.setChecked(True)
    _select(console, "uname -a")
    assert console.annotate_selection("command") is True
    _select(console, "login:")
    assert console.annotate_selection("expect_pass") is True

    buffer = CaptureBuffer()
    console.set_capture_buffer(buffer)
    console._generate_step()

    steps = buffer.steps()
    assert len(steps) == 1 and buffer.is_empty() is False
    step = steps[0]
    assert isinstance(step, FctStep)
    assert (step.category, step.type) == (CATEGORY_CONSOLE, "serial")
    assert step.channel == "dut"
    assert step.command == "uname -a"
    assert step.expect_pass == ["login:"]
    assert step.expect_fail == []
    assert step.params["send_enabled"] is True
    # the console annotations were consumed; the buffer keeps its own copy
    assert console.annotations() == []
    assert len(buffer.annotations()) == 2
    # Generate step is the ONLY writer: the console itself has no model
    assert not hasattr(console, "model")


def _select_range(console, start_needle, end_needle):
    doc = console.view.document()
    start = doc.find(start_needle)
    end = doc.find(end_needle)
    assert not start.isNull() and not end.isNull()
    cursor = doc.find(start_needle)
    cursor.setPosition(doc.find(end_needle).selectionEnd(),
                       cursor.MoveMode.KeepAnchor)
    console.view.setTextCursor(cursor)


def test_partial_tx_selection_expands_to_the_whole_command(console):
    console.btn_annotate.setChecked(True)
    console.append_message("TX", "uname -a")
    _select(console, "uname")
    assert console.annotate_selection("command") is True
    assert console.annotations()[-1].text == "uname -a"


def test_mixed_tx_rx_selection_is_rejected(console):
    console.btn_annotate.setChecked(True)
    console.append_message("TX", "reboot")
    console.append_message("RX", "rebooting now")
    _select_range(console, "reboot", "rebooting now")
    assert console.selection_kind() == ""
    assert console.annotate_selection("command") is False
    assert console.annotations() == []


def test_selection_across_two_rx_blocks_is_rejected(console):
    console.btn_annotate.setChecked(True)
    console.append_message("RX", "ready")
    console.append_message("RX", "done")
    _select_range(console, "ready", "done")
    assert console.selection_kind() == ""
    assert console.annotate_selection("expect_pass") is False
    assert console.annotations() == []
