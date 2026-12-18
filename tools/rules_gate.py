#!/usr/bin/env python3
"""Machine gate for docs/iron_rules.md.

Exit 0 = all rules pass.  Exit 1 = at least one violation.  The build
scripts call this before PyInstaller so a violated iron rule blocks the
artifact instead of becoming a code-review comment.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEPLOY_DIRS = ("dist", "build")
TEMP_PATTERNS = ("tmp_*.py", "debug_*.py", "fix_*.py", "scratch_*.py",
                 "test_tmp_*.py")
# M258: <deploy>/<bundle>/examples/ is the shipped demo asset tree.
# build_windows.ps1 copies the repository's examples/ there verbatim and
# those demo helpers legitimately include Python scripts (e.g.
# scripts/bt_adv.py).  That tree is demo data, not bundle source, so the
# "no Python source in a deployment directory" rule skips it; every other
# .py under dist/ and build/ is still flagged.
EXEMPT_DIR_NAMES = frozenset({"examples"})


def _is_exempt(path: Path, root: Path) -> bool:
    """True when *path* lives inside an ``examples`` folder of *root*."""
    return any(part in EXEMPT_DIR_NAMES
               for part in path.relative_to(root).parts[:-1])


def _scan_py(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return [p for p in directory.rglob("*.py")
            if p.is_file() and not _is_exempt(p, directory)]


def check(repo: Path = REPO) -> list[str]:
    errors: list[str] = []
    for name in DEPLOY_DIRS:
        for path in _scan_py(repo / name):
            errors.append(
                f"deployment dir contains Python source: {path.relative_to(repo)}")
    for pattern in TEMP_PATTERNS:
        for path in repo.glob(pattern):
            if path.is_file():
                errors.append(f"temporary script in repository root: {path.name}")
    req = repo / "requirements.txt"
    if req.is_file():
        text = req.read_text(encoding="utf-8")
        missing = [name for name in ("keyring", "pyvisa")
                   if not re.search(rf"^{name}[<>= ]", text, re.M)]
        if missing:
            errors.append(
                "requirements.txt must declare runtime hardware/credential "
                f"dependencies: {', '.join(missing)}")
    for spec in ("MTK_GUI.spec", "MTK_GUI_windows.spec"):
        path = repo / spec
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            if "keyring" not in text:
                errors.append(f"{spec}: keyring hidden import missing")
    return errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=REPO)
    args = parser.parse_args(argv)
    errors = check(args.repo)
    if errors:
        print("IRON RULES FAILED:")
        for error in errors:
            print(" -", error)
        return 1
    print("Iron rules: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
