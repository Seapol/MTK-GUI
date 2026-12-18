#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""User Guide code-baseline freshness checker and history generator.

The single source of truth is ``docs/help/doc_history.yaml``.  This tool
reports how many code commits have landed since each chapter/image baseline,
regenerates the static ``docs/help/doc_history.md`` audit table, and verifies
that the ledger still matches the files on disk and the git history.

Usage (from any cwd)::

    python tools/doc_freshness.py
    python tools/doc_freshness.py --chapter 01_overview.md --fail-on-stale
    python tools/doc_freshness.py --write
    python tools/doc_freshness.py --check
"""
from __future__ import annotations

import argparse
import datetime as _dt
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELP_DIR = ROOT / "docs" / "help"
IMAGES_DIR = HELP_DIR / "images"
LEDGER_PATH = HELP_DIR / "doc_history.yaml"
GENERATED_PATH = HELP_DIR / "doc_history.md"

_IMAGE_REF_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_TOP_KEYS = ("schema", "thresholds", "code_paths", "chapters", "images", "changelog")
_THRESHOLD_KEYS = ("warn_commits", "stale_commits", "warn_days", "stale_days")
_CHAPTER_FIELDS = ("code_ref", "updated", "basis", "history")
_IMAGE_FIELDS = ("code_ref", "captured", "history")
_CHANGELOG_FIELDS = ("hash", "date", "milestone", "chapters", "summary")


def classify_status(behind: int, days: int, thresholds: dict) -> str:
    """Return "STALE", "WARN" or "CURRENT" (stale checks first)."""
    if behind >= thresholds["stale_commits"] or days >= thresholds["stale_days"]:
        return "STALE"
    if behind >= thresholds["warn_commits"] or days >= thresholds["warn_days"]:
        return "WARN"
    return "CURRENT"


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _commit_exists(ref: str) -> bool:
    return _git("cat-file", "-e", f"{ref}^{{commit}}").returncode == 0


def _commit_date(ref: str) -> _dt.date | None:
    proc = _git("show", "-s", "--format=%cs", ref)
    if proc.returncode != 0:
        return None
    text = proc.stdout.strip()
    if not _DATE_RE.match(text):
        return None
    try:
        return _dt.date.fromisoformat(text)
    except ValueError:
        return None


def _count_behind(ref: str, code_paths: list[str]) -> int:
    proc = _git("rev-list", "--count", f"{ref}..HEAD", "--", *code_paths)
    if proc.returncode != 0:
        return 0
    text = proc.stdout.strip()
    return int(text) if text.isdigit() else 0


def _as_date(value: object) -> _dt.date | None:
    if isinstance(value, _dt.datetime):
        return None
    if isinstance(value, _dt.date):
        return value
    if isinstance(value, str) and _DATE_RE.match(value):
        try:
            return _dt.date.fromisoformat(value)
        except ValueError:
            return None
    return None


def _date_text(value: object) -> str:
    parsed = _as_date(value)
    return parsed.isoformat() if parsed else str(value)


def _chapter_files() -> list[str]:
    found: list[str] = []
    for folder in (HELP_DIR, HELP_DIR / "steps", HELP_DIR / "ref"):
        for path in folder.glob("*.md"):
            if path.name in ("doc_history.md", "manifest.md"):
                continue
            found.append(path.relative_to(HELP_DIR).as_posix())
    return sorted(found)


def _image_files() -> list[str]:
    return sorted(
        p.name for p in IMAGES_DIR.iterdir()
        if p.is_file() and not p.name.startswith("manifest")
    )


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _render_markdown(data: dict) -> str:
    chapters = data.get("chapters") or {}
    images = data.get("images") or {}
    changelog = data.get("changelog") or []

    lines = [
        "# User Guide change history",
        "",
        "Generated from `docs/help/doc_history.yaml` by `python tools/doc_freshness.py --write`. Do not edit by hand.",
        "",
        "## Chapter baselines",
        "",
        "| Chapter | Code baseline | Baseline date | Updated | Basis |",
        "|---|---|---|---|---|",
    ]
    for key in sorted(chapters):
        entry = chapters[key] or {}
        ref = str(entry.get("code_ref", ""))
        base_date = _commit_date(ref)
        lines.append(
            "| {} | {} | {} | {} | {} |".format(
                _cell(key),
                _cell(ref),
                _cell(base_date.isoformat() if base_date else ""),
                _cell(_date_text(entry.get("updated", ""))),
                _cell(entry.get("basis", "")),
            )
        )

    lines += [
        "",
        "## Image baselines",
        "",
        "| Image | Code baseline | Captured |",
        "|---|---|---|",
    ]
    for key in sorted(images):
        entry = images[key] or {}
        lines.append(
            "| {} | {} | {} |".format(
                _cell(key),
                _cell(entry.get("code_ref", "")),
                _cell(_date_text(entry.get("captured", ""))),
            )
        )

    lines += [
        "",
        "## Chapter history",
        "",
        "| Chapter | Date | Code baseline | Summary |",
        "|---|---|---|---|",
    ]
    for key in sorted(chapters):
        entry = chapters[key] or {}
        for item in entry.get("history") or []:
            lines.append(
                "| {} | {} | {} | {} |".format(
                    _cell(key),
                    _cell(_date_text(item.get("date", ""))),
                    _cell(item.get("code_ref", "")),
                    _cell(item.get("summary", "")),
                )
            )

    lines += [
        "",
        "## Image history",
        "",
        "| Image | Date | Code baseline | Summary |",
        "|---|---|---|---|",
    ]
    for key in sorted(images):
        entry = images[key] or {}
        for item in entry.get("history") or []:
            lines.append(
                "| {} | {} | {} | {} |".format(
                    _cell(key),
                    _cell(_date_text(item.get("date", ""))),
                    _cell(item.get("code_ref", "")),
                    _cell(item.get("summary", "")),
                )
            )

    lines += [
        "",
        "## Changelog (code commit -> chapters)",
        "",
        "| Hash | Date | Milestone | Chapters | Summary |",
        "|---|---|---|---|---|",
    ]
    if changelog:
        for item in changelog:
            chapters_text = ", ".join(str(c) for c in (item.get("chapters") or []))
            lines.append(
                "| {} | {} | {} | {} | {} |".format(
                    _cell(item.get("hash", "")),
                    _cell(_date_text(item.get("date", ""))),
                    _cell(item.get("milestone", "")),
                    _cell(chapters_text),
                    _cell(item.get("summary", "")),
                )
            )
    else:
        lines.append("_none yet_")

    return "\n".join(lines).rstrip("\n") + "\n"


def _write_generated(data: dict) -> None:
    GENERATED_PATH.write_text(
        _render_markdown(data), encoding="utf-8", newline="\n"
    )


def _load_ledger() -> tuple[dict | None, str | None]:
    try:
        with LEDGER_PATH.open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except FileNotFoundError:
        return None, f"missing ledger: {LEDGER_PATH.relative_to(ROOT).as_posix()}"
    except Exception as exc:  # noqa: BLE001 - report parse errors as problems
        return None, f"cannot parse {LEDGER_PATH.relative_to(ROOT).as_posix()}: {exc}"
    if not isinstance(data, dict):
        return None, "ledger top level must be a mapping"
    return data, None


def _validate_history(
    owner: str, history: object, problems: list[str], ref_cache: dict[str, bool]
) -> None:
    if not isinstance(history, list):
        problems.append(f"{owner}: history must be a list")
        return
    for index, item in enumerate(history):
        label = f"{owner}.history[{index}]"
        if not isinstance(item, dict):
            problems.append(f"{label}: must be a mapping")
            continue
        for field in ("date", "code_ref", "summary"):
            if field not in item:
                problems.append(f"{label}: missing field '{field}'")
        if "date" in item and _as_date(item.get("date")) is None:
            problems.append(f"{label}: invalid date {item.get('date')!r}")
        if "code_ref" in item:
            ref = item.get("code_ref")
            if not isinstance(ref, str) or not ref.strip():
                problems.append(f"{label}: code_ref must be a non-empty string")
            else:
                if ref not in ref_cache:
                    ref_cache[ref] = _commit_exists(ref)
                if not ref_cache[ref]:
                    problems.append(f"{label}: code_ref {ref!r} does not resolve in git")
        if "summary" in item and not isinstance(item.get("summary"), str):
            problems.append(f"{label}: summary must be a string")


def _validate_ref(
    label: str, entry: dict, problems: list[str], ref_cache: dict[str, bool]
) -> str | None:
    ref = entry.get("code_ref")
    if not isinstance(ref, str) or not ref.strip():
        problems.append(f"{label}: code_ref must be a non-empty string")
        return None
    if ref not in ref_cache:
        ref_cache[ref] = _commit_exists(ref)
    if not ref_cache[ref]:
        problems.append(f"{label}: code_ref {ref!r} does not resolve in git")
    return ref


def _validate_ledger(data: dict) -> list[str]:
    problems: list[str] = []
    ref_cache: dict[str, bool] = {}

    keys = set(data.keys())
    for key in _TOP_KEYS:
        if key not in keys:
            problems.append(f"missing top-level key: {key}")
    for key in sorted(keys - set(_TOP_KEYS)):
        problems.append(f"unexpected top-level key: {key}")

    if data.get("schema") != 1:
        problems.append(f"schema must be 1, got {data.get('schema')!r}")

    thresholds = data.get("thresholds")
    if not isinstance(thresholds, dict):
        problems.append("thresholds must be a mapping")
    else:
        for key in _THRESHOLD_KEYS:
            if key not in thresholds:
                problems.append(f"thresholds: missing '{key}'")
            elif not isinstance(thresholds[key], int) or isinstance(thresholds[key], bool):
                problems.append(f"thresholds.{key}: must be an integer")

    code_paths = data.get("code_paths")
    if not isinstance(code_paths, list) or not code_paths or not all(
        isinstance(x, str) and x.strip() for x in code_paths
    ):
        problems.append("code_paths must be a non-empty list of strings")

    chapters = data.get("chapters")
    if not isinstance(chapters, dict):
        problems.append("chapters must be a mapping")
        chapters = {}
    else:
        expected = set(_chapter_files())
        actual = set(chapters.keys())
        for key in sorted(expected - actual):
            problems.append(f"missing chapter entry: {key}")
        for key in sorted(actual - expected):
            problems.append(f"extra chapter entry: {key}")
        for key in sorted(actual):
            label = f"chapters[{key!r}]"
            entry = chapters[key]
            if not isinstance(entry, dict):
                problems.append(f"{label}: must be a mapping")
                continue
            for field in _CHAPTER_FIELDS:
                if field not in entry:
                    problems.append(f"{label}: missing field '{field}'")
            if "code_ref" in entry:
                _validate_ref(label, entry, problems, ref_cache)
            if "updated" in entry and _as_date(entry.get("updated")) is None:
                problems.append(f"{label}: invalid updated date {entry.get('updated')!r}")
            if "basis" in entry and entry.get("basis") not in ("backfill", "audited"):
                problems.append(f"{label}: basis must be 'backfill' or 'audited'")
            if "history" in entry:
                _validate_history(label, entry.get("history"), problems, ref_cache)

    images = data.get("images")
    if not isinstance(images, dict):
        problems.append("images must be a mapping")
        images = {}
    else:
        expected = set(_image_files())
        actual = set(images.keys())
        for key in sorted(expected - actual):
            problems.append(f"missing image entry: {key}")
        for key in sorted(actual - expected):
            problems.append(f"extra image entry: {key}")
        for key in sorted(actual):
            label = f"images[{key!r}]"
            entry = images[key]
            if not isinstance(entry, dict):
                problems.append(f"{label}: must be a mapping")
                continue
            for field in _IMAGE_FIELDS:
                if field not in entry:
                    problems.append(f"{label}: missing field '{field}'")
            if "code_ref" in entry:
                _validate_ref(label, entry, problems, ref_cache)
            if "captured" in entry and _as_date(entry.get("captured")) is None:
                problems.append(f"{label}: invalid captured date {entry.get('captured')!r}")
            if "history" in entry:
                _validate_history(label, entry.get("history"), problems, ref_cache)

    changelog = data.get("changelog")
    if not isinstance(changelog, list):
        problems.append("changelog must be a list")
    else:
        chapter_keys = set(chapters.keys()) if isinstance(chapters, dict) else set()
        for index, item in enumerate(changelog):
            label = f"changelog[{index}]"
            if not isinstance(item, dict):
                problems.append(f"{label}: must be a mapping")
                continue
            for field in _CHANGELOG_FIELDS:
                if field not in item:
                    problems.append(f"{label}: missing field '{field}'")
            if "hash" in item:
                ref = item.get("hash")
                if not isinstance(ref, str) or not ref.strip():
                    problems.append(f"{label}: hash must be a non-empty string")
                else:
                    if ref not in ref_cache:
                        ref_cache[ref] = _commit_exists(ref)
                    if not ref_cache[ref]:
                        problems.append(f"{label}: hash {ref!r} does not resolve in git")
            if "date" in item and _as_date(item.get("date")) is None:
                problems.append(f"{label}: invalid date {item.get('date')!r}")
            if "chapters" in item:
                listed = item.get("chapters")
                if not isinstance(listed, list):
                    problems.append(f"{label}: chapters must be a list")
                else:
                    for chapter in listed:
                        if chapter not in chapter_keys:
                            problems.append(
                                f"{label}: chapters references unknown chapter {chapter!r}"
                            )

    expected_md = _render_markdown(data)
    if not GENERATED_PATH.exists():
        problems.append("missing generated file: docs/help/doc_history.md")
    else:
        current_md = GENERATED_PATH.read_text(encoding="utf-8")
        if current_md != expected_md:
            problems.append("docs/help/doc_history.md is out of date; run --write")

    return problems


def _row_data(chapters: dict, images: dict, thresholds: dict) -> tuple[list[list[str]], list[list[str]]]:
    chapter_rows: list[list[str]] = []
    for key in sorted(chapters):
        entry = chapters[key] or {}
        ref = str(entry.get("code_ref", ""))
        commit_day = _commit_date(ref)
        days = (date_today() - commit_day).days if commit_day else 0
        behind = _count_behind(ref, _CODE_PATHS_CACHE[0])
        status = classify_status(behind, days, thresholds)
        chapter_rows.append([
            key,
            ref,
            commit_day.isoformat() if commit_day else "?",
            _date_text(entry.get("updated", "")),
            str(entry.get("basis", "")),
            str(behind),
            str(days),
            status,
        ])

    image_rows: list[list[str]] = []
    for key in sorted(images):
        entry = images[key] or {}
        ref = str(entry.get("code_ref", ""))
        commit_day = _commit_date(ref)
        days = (date_today() - commit_day).days if commit_day else 0
        behind = _count_behind(ref, _CODE_PATHS_CACHE[0])
        status = classify_status(behind, days, thresholds)
        image_rows.append([
            key,
            ref,
            commit_day.isoformat() if commit_day else "?",
            _date_text(entry.get("captured", "")),
            str(behind),
            str(days),
            status,
        ])
    return chapter_rows, image_rows


_CODE_PATHS_CACHE: list[list[str]] = [["mtkgui"]]


def date_today() -> _dt.date:
    return _dt.date.today()


def _print_table(headers: list[str], rows: list[list[str]]) -> None:
    widths = [len(h) for h in headers]
    for row in rows:
        for i, value in enumerate(row):
            widths[i] = max(widths[i], len(value))
    print("  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)))
    for row in rows:
        print("  ".join(v.ljust(widths[i]) for i, v in enumerate(row)))


def _referenced_images(chapter_key: str, images: dict) -> list[str]:
    path = HELP_DIR / chapter_key
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    found: list[str] = []
    for src in _IMAGE_REF_RE.findall(text):
        if not src.startswith("images/"):
            continue
        name = Path(src).name
        if name in images and name not in found:
            found.append(name)
    return found


def _emit_table(
    chapter_rows: list[list[str]],
    image_rows: list[list[str]],
) -> None:
    if chapter_rows:
        _print_table(
            ["CHAPTER", "BASELINE", "DATE", "UPDATED", "BASIS", "BEHIND", "DAYS", "STATUS"],
            chapter_rows,
        )
    if chapter_rows and image_rows:
        print()
    if image_rows:
        _print_table(
            ["IMAGE", "BASELINE", "DATE", "CAPTURED", "BEHIND", "DAYS", "STATUS"],
            image_rows,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chapter", help="restrict output to one chapter and its referenced images")
    parser.add_argument("--write", action="store_true", help="regenerate docs/help/doc_history.md")
    parser.add_argument("--check", action="store_true", help="verify the ledger and generated file")
    parser.add_argument("--fail-on-stale", action="store_true", help="exit 1 if a selected item is STALE")
    args = parser.parse_args(argv)

    data, error = _load_ledger()
    if error or data is None:
        print(error or "cannot load ledger", file=sys.stderr)
        return 1

    if args.write:
        _write_generated(data)
        print("wrote docs/help/doc_history.md")
        return 0

    if args.check:
        problems = _validate_ledger(data)
        if problems:
            for problem in problems:
                print(problem)
            return 1
        print(
            "OK: {} chapters, {} images, {} changelog entries; doc_history.md is up to date".format(
                len(data.get("chapters") or {}),
                len(data.get("images") or {}),
                len(data.get("changelog") or []),
            )
        )
        return 0

    chapters = data.get("chapters") or {}
    images = data.get("images") or {}
    thresholds = data.get("thresholds") or {}
    _CODE_PATHS_CACHE[0] = list(data.get("code_paths") or ["mtkgui"])

    if args.chapter:
        if args.chapter not in chapters:
            print(f"unknown chapter: {args.chapter}", file=sys.stderr)
            return 2
        keys = [args.chapter]
        image_keys = _referenced_images(args.chapter, images)
    else:
        keys = sorted(chapters)
        image_keys = sorted(images)

    all_chapter_rows, all_image_rows = _row_data(chapters, images, thresholds)
    chapter_by_key = {row[0]: row for row in all_chapter_rows}
    image_by_key = {row[0]: row for row in all_image_rows}
    chapter_rows = [chapter_by_key[k] for k in keys if k in chapter_by_key]
    image_rows = [image_by_key[k] for k in image_keys if k in image_by_key]
    _emit_table(chapter_rows, image_rows)

    if args.fail_on_stale:
        stale = any(row[-1] == "STALE" for row in chapter_rows + image_rows)
        return 1 if stale else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())