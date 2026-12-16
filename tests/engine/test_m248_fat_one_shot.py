# -*- coding: utf-8 -*-
"""M248: the FAT suite runs ONCE and its one Summary feeds every FAT row.

The 1.3.1 plan started ``fat.py --only-tests <id>`` once per row: 24
script starts, 24 setup banners (wiring diagram + SETUP CHECKLIST) and
24 Summary tables in the DUT report - 214 KB of log for a 42-second run.
The 1.3.2 plan runs the whole suite on the first FAT row and every later
row reads its own line out of that single table.

These tests pin the two things that silently regressed before:

* the shipped plan keeps the one-shot shape (no ``--only-tests`` inside
  any ``FAT:`` step, exactly one step carries ``parse_summary: true``,
  every other step is display only), and
* every ``fat_item`` selector in that plan still resolves against a real
  one-shot Summary table captured from the board on 2026-12-14
  (``tests/fixtures/fat_summary_oneshot_20261214.txt``, trimmed from the
  live COM4 capture: 37 rows, PASS 24 / WARN 1 / INFO 11 / SKIP 1).
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from mtkgui import project_config
from mtkgui.engine.fct_test_runner import (
    FctTestRunner, parse_fat_summary, strip_ansi)

ROOT = Path(__file__).resolve().parents[2]
PLAN = (ROOT / "examples/fct_frdm_imx93"
        / "FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml")
FIXTURE = ROOT / "tests/fixtures/fat_summary_oneshot_20261214.txt"

FAT_NAME_RE = re.compile(r"\s*-\s*name:\s*'?(FAT: [^'\n]*)'?")
STEP_RE = re.compile(r"^  - name:")


def _fat_rows() -> list[dict]:
    """The ``FAT:`` steps of the shipped plan, one dict per step.

    M254h: the FCT cases live inside the release's
    ``fct_build.fct_sequence_cases_yaml`` block, so the plan is parsed
    instead of grepped - ``text`` is the step's YAML dump.
    """
    document = project_config.load_config(PLAN)
    module = document["yaml_build"]["modules"]["fct_build"]
    raw = module["fct_sequence_cases_yaml"]
    if isinstance(raw, list):
        raw = "\n".join(raw)
    cases = yaml.safe_load(raw) or []
    rows: list[dict] = []
    for case in cases:
        name = str(case.get("name") or "")
        if not name.startswith("FAT: "):
            continue
        rows.append({"name": name,
                     "text": yaml.safe_dump(case, sort_keys=False)})
    return rows


# ------------------------------------------------- the shipped plan shape
def test_no_fat_step_starts_the_script_per_row():
    offenders = [r["name"] for r in _fat_rows() if "--only-tests" in r["text"]]
    assert not offenders, offenders


def test_exactly_one_step_runs_the_suite():
    rows = _fat_rows()
    runners = [r for r in rows if "parse_summary: true" in r["text"]]
    assert len(rows) == 26, [r["name"] for r in rows]
    assert len(runners) == 1, [r["name"] for r in runners]
    runner = runners[0]
    assert "python3 -u fat.py" in runner["text"], runner["name"]
    assert "--mqs-no-user-confirm" in runner["text"], runner["text"]
    assert "--no-progress" in runner["text"], runner["text"]


def test_every_other_step_is_display_only():
    for row in _fat_rows():
        if "parse_summary: true" in row["text"]:
            continue
        assert re.search(r"fat_item:\s*'?[^'\n]+'?", row["text"]), \
            row["name"]
        assert re.search(r"send_enabled:\s*false", row["text"]), row["name"]
        assert not re.search(r"^\s+send:\s*\S", row["text"], re.M), row["name"]


# --------------------------------- one real summary -> every row resolves
def test_fixture_is_one_single_summary_table():
    text = FIXTURE.read_text(encoding="utf-8")
    anchors = [ln for ln in strip_ansi(text).splitlines()
               if ln.strip() == "Summary:"]
    assert len(anchors) == 1
    assert "\x1b[" in text, "the real capture carries ANSI colour codes"


def test_real_summary_parses_into_37_rows():
    rows = parse_fat_summary(FIXTURE.read_text(encoding="utf-8"))
    assert len(rows) == 37
    statuses = {}
    for _idx, _name, status, _dur in rows:
        statuses[status] = statuses.get(status, 0) + 1
    assert statuses == {"PASS": 24, "WARN": 1, "INFO": 11, "SKIP": 1}


def test_every_fat_item_selector_exists_in_the_real_summary():
    names = {name for _i, name, _s, _d in
             parse_fat_summary(FIXTURE.read_text(encoding="utf-8"))}
    missing = []
    for row in _fat_rows():
        raw = row["text"].split("fat_item:")[1].splitlines()[0]
        value = raw.replace("'", "").strip()
        # a selector may list several accepted names ("A, B")
        parts = [value] + [p.strip() for p in value.split(",")]
        if not any(p and p in names for p in parts):
            missing.append((row["name"], value))
    assert not missing, missing


# ------------------------------- guard when a plan slips back to per-row
def test_multi_table_capture_is_reported_in_the_step_detail():
    text = FIXTURE.read_text(encoding="utf-8")
    runner = FctTestRunner(config=None)
    verdict, detail, extras = runner._expand_fat_summary(text)
    assert verdict == "PASS"
    assert "Summary tables" not in detail
    assert len(extras) == 37

    verdict, detail, extras = runner._expand_fat_summary(text + text)
    assert verdict == "PASS", "the rows are still valid, verdict unchanged"
    assert "2 Summary tables in one capture" in detail
    assert len(extras) == 37, "only the last table's rows are used"