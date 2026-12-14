# -*- coding: utf-8 -*-
"""M247: product-agnostic console compaction for the DUT appendix.

The appendix used to print a transcript verbatim, so any log that a DUT
emitted with the usual progress idioms (carriage-return frames, backspace
erase-and-reprint, a preamble reprinted per test) arrived as thousands of
unreadable lines or was dropped altogether.  These tests pin the generic
rules - none of them knows about a product, a suite name or a file:

1. terminal replay: ``\\r`` rewrites, ``\\b`` deletes, ANSI is decoded;
2. a blank run becomes one blank line, trailing blanks disappear;
3. an identical run becomes one line plus ``(xN)``;
4. a repeated block (>= 12 lines) becomes one ``[+N lines repeated]``;
5. an over-budget transcript yields a verdict-context excerpt.
"""
from __future__ import annotations

from mtkgui.report_console import (
    APPENDIX_MAX_LINES,
    build_excerpt,
    compact,
    render_html,
    sanitize,
    wrapped_lines,
)


# ------------------------------------------------------------- rule 1
def test_backspace_frames_keep_only_the_last_frame():
    text = "Bit Flip : " + "".join("\b" * 11 + f"setting   {index}"
                                   for index in range(4))
    assert compact(text) == "setting   3"
    assert "\b" not in sanitize(text)
    assert "\b" not in render_html(text)


def test_backspace_never_eats_the_previous_line():
    assert compact("first line\n\b\b\bsecond") == "first line\nsecond"


def test_carriage_return_and_backspace_compose():
    text = "10%\r20%\rprogress \b\b\b\b\b\b\b\b\b\b\b\b25%"
    assert compact(text) == "25%"


def test_plain_control_bytes_do_not_print():
    assert compact("a\x07b\x00c") == "abc"


# ------------------------------------------------------------- rule 2
def test_blank_runs_collapse_and_trailing_blanks_go():
    assert compact("\n\n\n\nalpha\n\n\n\nbeta\n\n\n") == "alpha\n\nbeta"


# ------------------------------------------------------------- rule 3
def test_identical_runs_fold_with_a_count():
    assert compact("x\ny\ny\ny\nz") == "x\ny  (x3)\nz"
    # a single occurrence keeps the line untouched
    assert compact("a\nb\na") == "a\nb\na"


# ------------------------------------------------------------- rule 4
def _block(tag: str, lines: int = 20) -> list[str]:
    return [f"{tag} line {index}" for index in range(lines)]


def test_repeated_block_folds_into_one_marker():
    text = "\n".join(["head"] + _block("preamble") + ["TEST ONE"]
                     + _block("preamble") + ["TEST TWO"])
    out = compact(text).split("\n")
    markers = [line for line in out if line.startswith("[+")]
    assert markers == ['[+20 lines repeated: "preamble line 0"]']
    # both unique neighbours survive - only the duplicate is folded
    assert "TEST ONE" in out and "TEST TWO" in out
    # 1 head + 20 block + 1 marker + 2 unique lines
    assert len(out) == 24


def test_only_the_identical_part_of_a_changed_block_is_folded():
    first = _block("block")
    second = list(first)
    second[7] = "block line 7 CHANGED"
    out = compact("\n".join(["head"] + first + second)).split("\n")
    markers = [line for line in out if line.startswith("[+")]
    # lines 8..19 of the copy are still byte-identical -> 12 fold, 7 kept
    assert markers == ['[+12 lines repeated: "block line 8"]']
    assert "block line 7 CHANGED" in out


def test_a_block_with_no_long_identical_run_is_kept():
    first = _block("block")
    second = [line + " (changed)" for line in first]
    out = compact("\n".join(["head"] + first + second)).split("\n")
    assert not any(line.startswith("[+") for line in out)


def test_short_repeats_are_not_folded_as_blocks():
    # 5 identical lines are covered by rule 3, not by the block rule
    text = "\n".join(["head"] + ["same"] * 5 + ["tail"])
    assert compact(text) == "head\nsame  (x5)\ntail"


def test_compaction_is_idempotent():
    text = "\n".join(["head"] + _block("preamble") + ["TEST ONE"]
                     + _block("preamble") + ["TEST TWO"]
                     + ["y", "y", "y", "", "", "z"])
    once = compact(text)
    assert compact(once) == once


# ------------------------------------------------------------- rule 5
def _big_log(lines: int = 2000, step: int = 100) -> str:
    body = [f"item {index:04d} running" for index in range(lines)]
    for index in range(0, lines, step):
        body[index] = f"[PASS] item {index:04d}"
    body[lines // 2 + 3] = "[FAIL] item exploded"
    return "\n".join(body)


def test_wrapped_lines_measures_the_compacted_form():
    repetitive = "\n".join(["same preamble"] * 40 + ["tail"])
    assert wrapped_lines(repetitive) < wrapped_lines(repetitive,
                                                     compacted=False)


def test_excerpt_keeps_every_verdict_and_marks_the_gaps():
    text = _big_log()
    assert wrapped_lines(text) > APPENDIX_MAX_LINES
    lines, kept, total = build_excerpt(text, APPENDIX_MAX_LINES)
    plain = ["".join(char for char, _ in line) for line in lines]
    assert total == 2000
    assert len(lines) <= APPENDIX_MAX_LINES
    assert kept < total
    assert any(line.startswith("[PASS]") for line in plain)
    assert any(line.startswith("[FAIL]") for line in plain)
    assert any("omitted" in line for line in plain)


def test_excerpt_colours_pass_green_and_fail_red():
    from mtkgui.report_console import excerpt_html

    html = excerpt_html(_big_log(), APPENDIX_MAX_LINES, dump_name="d.txt")
    assert "color:#00cd00" in html          # PASS
    assert "color:#ff0000" in html          # FAIL
    assert "Full ASCII transcript: d.txt" in html
    assert "(2000 raw lines)" in html


def test_excerpt_without_a_verdict_word_keeps_the_head():
    text = "\n".join(f"noise {index}" for index in range(3000))
    lines, kept, total = build_excerpt(text, APPENDIX_MAX_LINES)
    assert total == 3000
    assert kept == APPENDIX_MAX_LINES - 1
    assert "noise 0" in "".join(char for char, _ in lines[0])
    assert any("omitted" in "".join(char for char, _ in line)
               for line in lines)


def test_a_compacted_log_inside_the_budget_is_rendered_whole():
    text = "\n".join(["same preamble"] * 900 + ["tail"])
    html = render_html(text)
    assert "(x900)" in html
    assert "menlo" in html.lower()


# ------------------------------------------------------------- page shape
def test_paged_appendix_uses_one_table_row_per_line():
    from mtkgui.report_console import PAGE_BREAK_HTML

    text = "\n".join(f"line {index:03d} " + "y" * 40 for index in range(250))
    html = render_html(text, wrap=110, paged=True, break_first=True)
    assert html.startswith(PAGE_BREAK_HTML)
    assert html.count("<table") == 1          # one table, many rows
    assert html.count("<tr>") == 250           # one row per display line
    assert "<br>" not in html                  # a line never shares a row


def test_paged_appendix_splits_a_wrapped_line_into_two_rows():
    text = "\n".join(f"{index:03d}" + "z" * 217 for index in range(10))
    html = render_html(text, wrap=110, paged=True)
    assert html.count("<tr>") == 20            # 220 chars -> two rows each


def test_paged_appendix_keeps_blank_lines_tall():
    html = render_html("a\n\nb", paged=True)
    assert html.count("<tr>") == 3
    assert "&nbsp;</td></tr>" in html          # the blank line is not 0 px


def test_without_paged_the_transcript_stays_one_table():
    html = render_html("\n".join(f"n{index}" for index in range(200)))
    assert html.count("<table") == 1
    assert "page-break" not in html