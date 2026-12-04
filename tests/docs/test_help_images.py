# -*- coding: utf-8 -*-
"""M189 C — image links, orphans and the retake manifest.

Three gates:
  * every Markdown / HTML image reference resolves to a file under
    docs/help/ (no broken links);
  * no image file under docs/help/images/ is unaccounted for (referenced
    by a markdown file or listed in the manifest);
  * the manifest parses and lists exactly the image set on disk.

The manifest is authored in M189 D, so the two manifest-dependent tests
skip until it lands.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
_HELP = _REPO / "docs" / "help"
_IMAGES = _HELP / "images"

_MD_IMAGE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")
_HTML_IMAGE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']')


def _md_files() -> list[Path]:
    return sorted(_HELP.rglob("*.md"))


def _image_files() -> set[str]:
    return {
        p.name for p in _IMAGES.iterdir()
        if p.is_file() and not p.name.startswith("manifest")
    }


def _referenced_images() -> set[str]:
    refs: set[str] = set()
    for md in _md_files():
        text = md.read_text(encoding="utf-8")
        for src in _MD_IMAGE.findall(text) + _HTML_IMAGE.findall(text):
            if src.startswith(("http://", "https://", "data:", "#")):
                continue
            target = _HELP / src
            if target.is_file():
                refs.add(target.name)
    return refs


def _manifest_path() -> Path | None:
    for name in ("manifest.md", "manifest.csv"):
        path = _IMAGES / name
        if path.is_file():
            return path
    return None


def _manifest_files() -> set[str]:
    path = _manifest_path()
    if path is None:
        return set()
    files: set[str] = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 2:
            continue
        file_cell = cells[1]
        if not file_cell or file_cell == "file" or file_cell.startswith("-"):
            continue
        files.add(file_cell)
    return files


def test_image_references_resolve() -> None:
    broken: list[tuple[str, str]] = []
    for md in _md_files():
        text = md.read_text(encoding="utf-8")
        for src in _MD_IMAGE.findall(text) + _HTML_IMAGE.findall(text):
            if src.startswith(("http://", "https://", "data:", "#")):
                continue
            if not (_HELP / src).is_file():
                broken.append((str(md), src))
    assert not broken, f"broken image links: {broken}"


def test_no_orphan_images() -> None:
    if _manifest_path() is None:
        pytest.skip("image manifest not present yet (lands in M189 D)")
    accounted = _referenced_images() | _manifest_files()
    orphans = sorted(_image_files() - accounted)
    assert not orphans, f"orphan images (referenced nowhere): {orphans}"


def test_manifest_matches_image_set() -> None:
    path = _manifest_path()
    if path is None:
        pytest.skip("image manifest not present yet (lands in M189 D)")
    listed = _manifest_files()
    actual = _image_files()
    missing = sorted(actual - listed)
    dangling = sorted(listed - actual)
    assert not missing, f"images missing from the manifest: {missing}"
    assert not dangling, f"manifest lists files that do not exist: {dangling}"
