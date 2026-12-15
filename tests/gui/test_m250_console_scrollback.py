"""M250: the console keeps a bounded scrollback.

A production shift pushes tens of thousands of lines through the Serial
/ SSH tabs.  The view used to keep every one of them, so memory and the
cost of each new layout grew with the shift.  These tests pin the cap,
the bookkeeping shift that keeps annotate/record provenance aligned,
and the fact that trimming never touches the line being streamed.
"""

import pytest

from mtkgui.widgets.console_widget import (MAX_SCROLLBACK_BLOCKS,
                                          _TRIM_CHUNK, ConsoleWidget)


@pytest.fixture
def console(qapp):
    widget = ConsoleWidget("serial", "Serial", "serial")
    yield widget
    widget.deleteLater()


def _fill(console, count):
    for i in range(count):
        console.append_rx("RX", f"line {i} ok\r\n".encode())


def test_scrollback_is_bounded(console):
    _fill(console, MAX_SCROLLBACK_BLOCKS + 3 * _TRIM_CHUNK)
    doc = console.view.document()
    assert doc.blockCount() <= MAX_SCROLLBACK_BLOCKS + _TRIM_CHUNK
    text = console.view.toPlainText()
    assert "line 0 " not in text
    assert f"line {MAX_SCROLLBACK_BLOCKS + 3 * _TRIM_CHUNK - 1} " in text


def test_trim_shifts_block_provenance(console):
    _fill(console, MAX_SCROLLBACK_BLOCKS + 2 * _TRIM_CHUNK)
    doc = console.view.document()
    kinds = console._block_kinds
    # every surviving block still carries its kind at its NEW number
    assert kinds[doc.blockCount() - 2] == "rx"
    assert max(kinds) <= doc.blockCount()
    assert min(kinds) >= 0


def test_trim_keeps_annotations_aligned(console):
    from mtkgui.gui.yamlbuild.fct_capture import CaptureAnnotation

    _fill(console, 10)
    doc = console.view.document()
    position = doc.lastBlock().previous().position()
    console._annotations = [
        CaptureAnnotation("line 9 ok", "expected_pass", "serial",
                          position=position)]
    _fill(console, MAX_SCROLLBACK_BLOCKS + _TRIM_CHUNK)
    # the annotated line is far in the past -> its position went negative
    # and the note is forgotten, never mis-pointed at another line
    assert all(note.position >= 0 for note in console._annotations)


def test_recent_annotation_survives_trim(console):
    from mtkgui.gui.yamlbuild.fct_capture import CaptureAnnotation

    _fill(console, MAX_SCROLLBACK_BLOCKS + _TRIM_CHUNK)
    doc = console.view.document()
    block = doc.lastBlock().previous()
    console._annotations = [
        CaptureAnnotation(block.text(), "expected_pass", "serial",
                          position=block.position())]
    _fill(console, 5)
    note = console._annotations[0]
    assert note.position >= 0
    assert console.view.document().findBlock(note.position).text() == note.text


def test_open_stream_line_survives_trim(console):
    _fill(console, MAX_SCROLLBACK_BLOCKS + _TRIM_CHUNK)
    console.append_rx("RX", b"partial line without newline")
    _fill(console, _TRIM_CHUNK)
    text = console.view.toPlainText()
    assert "partial line without newline" in text
