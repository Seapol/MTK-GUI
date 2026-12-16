# -*- coding: utf-8 -*-
"""M254h: stage the shipped examples beside the executable.

Usage:
    python scripts/stage_examples.py [src] [dst]

Copies ``examples/`` to ``<dist>/MTK_GUI/examples`` (beside the exe, NOT
inside ``_internal``), skips runtime junk and raises ``FileNotFoundError``
naming every missing required entry, so a broken build fails loudly.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ICT_RELEASE = "S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml"
FCT_RELEASE = "FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml"

#: runtime junk that must never be shipped
JUNK_DIRS = ("__pycache__", "_run_work", "reports", "state")
JUNK_FILES = ("fat_result.json", "fat.log", ".DS_Store")

#: entries the shipped payload MUST carry
REQUIRED = (
    f"ict_96624/{ICT_RELEASE}",
    "ict_96624/sample_output",
    f"fct_frdm_imx93/{FCT_RELEASE}",
    "fct_frdm_imx93/assets",
    "fct_frdm_imx93/README.md",
    "README.md",
)


def _ignore(_dir, names):
    return [name for name in names
            if name in JUNK_DIRS or name in JUNK_FILES
            or name.endswith((".pyc", ".pyo"))]


def stage_examples(src_dir, dst_dir) -> int:
    """Copy ``src_dir`` to ``dst_dir`` (replacing it) and validate it.

    Returns the number of staged files.  Raises FileNotFoundError naming
    every missing entry.
    """
    src = Path(src_dir)
    dst = Path(dst_dir)
    if not src.is_dir():
        raise FileNotFoundError(f"examples source missing: {src}")
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=_ignore)
    missing = [rel for rel in REQUIRED if not (dst / rel).exists()]
    missing += [rel for rel in ("design_files/96317", "design_files/97122")
                if (src / "design_files").is_dir()
                and not (dst / rel).exists()]
    if missing:
        raise FileNotFoundError(
            "staged examples are incomplete: " + ", ".join(missing))
    return sum(1 for path in dst.rglob("*") if path.is_file())


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    root = Path(__file__).resolve().parents[1]
    src = Path(args[0]) if args else root / "examples"
    dst = Path(args[1]) if len(args) > 1 else root / "dist" / "MTK_GUI" / "examples"
    try:
        count = stage_examples(src, dst)
    except FileNotFoundError as exc:
        print(f"[FAIL] {exc}")
        return 1
    print(f"[OK] staged {count} file(s) -> {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
