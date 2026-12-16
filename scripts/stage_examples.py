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
ICT_96317_RELEASE = (
    "FRDM-IMXRT700_96317_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml")
ICT_97122_RELEASE = (
    "X-RING-OPTIC-ETH_97122_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml")
FCT_RELEASE = "FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml"
FCT_DEPLOY_ASSETS = (
    "assets_FRDM-IMX93/drivers/load_rf_drivers.sh",
    "assets_FRDM-IMX93/scripts/connect_wifi.sh",
    "assets_FRDM-IMX93/scripts/bt_adv.py",
    "assets_FRDM-IMX93/frdm_imx93_board_test.zip",
)

#: runtime junk that must never be shipped
JUNK_DIRS = ("__pycache__", "_run_work", "reports", "state")
JUNK_FILES = ("fat_result.json", "fat.log", ".DS_Store")

#: entries the shipped payload MUST carry (unconditional - a missing
#: entry fails the build instead of shipping an incomplete folder)
ICT_DESIGN = (
    "NET-96624_A.net", "BoM-750-96624.xlsx", "SPF-96624_A.pdf",
    "94936_X-S32N79-RDB_SPREADSHEET_RevB2.xlsx", "MTK_ICT_96624_revA.xlsx",
)
ICT_96317_DESIGN = (
    "NET-96317_A.net", "BOM-750-96317.xlsx", "SPF-96317_a.pdf",
    "96317_FRDM-IMXRT700_SPREADSHEET_revA_for production(1).xlsx",
    "MTK_ICT_96317_revC.xlsx",
)
ICT_97122_DESIGN = (
    "NET-97122_A.net", "BOM-750-97122.xlsx", "spf-97122_A.pdf",
    "97122_X-RING-OPTIC-ETH_SPREADSHEET_revA2.xlsx",
    "MTK_ICT_97122_revA.xlsx",
)
DESIGN_FILES = {
    "29420": ("BOM-750-29420.xlsx", "NET-29420_H.net", "SPF-29420_H1.pdf"),
    "94923": ("BOM-750-94923.xlsx", "NET-94923_A.net", "spf-94923_A.pdf"),
    "95308": ("NET-95308_D.net", "SPF-95308_D1.pdf"),
    "95987": ("NET-95987_B.net", "SPF-95987_a.pdf"),
    "95995": ("NET-95995_A.net", "SPF-95995_a.pdf"),
    "96317": ("96317_FRDM-IMXRT700_SPREADSHEET_revA_for production(1).xlsx",
              "BOM-750-96317.xlsx", "MTK_ICT_96317_revC.xlsx",
              "MTK_ICT_96317_v1.xlsx", "NET-96317_A.net",
              "SPF-96317_a.pdf"),
    "97122": ("97122_X-RING-OPTIC-ETH_SPREADSHEET_revA2.xlsx",
              "BOM-750-97122.xlsx", "NET-97122_A.net", "spf-97122_A.pdf"),
}
REQUIRED = (
    f"ict_96624/{ICT_RELEASE}",
    "ict_96624/sample_output",
    f"ict_96317/{ICT_96317_RELEASE}",
    "ict_96317/README.md",
    f"ict_97122/{ICT_97122_RELEASE}",
    "ict_97122/README.md",
    f"fct_frdm_imx93/{FCT_RELEASE}",
    "fct_frdm_imx93/assets",
    "fct_frdm_imx93/README.md",
    "README.md",
    "design_files/README.md",
) + tuple(f"fct_frdm_imx93/{name}" for name in FCT_DEPLOY_ASSETS) + tuple(
    f"ict_96624/{name}" for name in ICT_DESIGN) + tuple(
    f"ict_96317/{name}" for name in ICT_96317_DESIGN) + tuple(
    f"ict_97122/{name}" for name in ICT_97122_DESIGN) + tuple(
    f"design_files/{key}/{name}"
    for key, names in DESIGN_FILES.items() for name in names)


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
