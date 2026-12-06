#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the User Guide as a static HTML site into docs/help/_build/.

    python scripts/build_help.py

每章渲染为带样式 + 章节导航 + 上一章/下一章的独立 HTML 页，截图复制
为相对路径（_build/images/）。_open_help 在应用内是实时渲染，本脚本
只用于发布 / 离线浏览。docs/help/*.md 改完后重跑即可。
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "docs" / "help" / "_build"


def main() -> int:
    from mtkgui.gui.help_content import (
        CHAPTERS,
        HELP_ROOT,
        guide_page_html,
        topic_page_html,
        version_history_page_html,
    )

    if OUT.exists():                          # regen from scratch
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    shutil.copytree(HELP_ROOT / "images", OUT / "images", dirs_exist_ok=True)

    def relativize(page: str) -> str:
        # temp-dir file:// image URIs -> relative _build/images/ paths
        page = re.sub(
            r'src="file://[^"]*/images/([^"]+)"',
            r'src="images/\1"', page)
        # temp-dir sibling chapter links -> relative html files
        return page.replace('href="mtkgui-help://', 'href="')

    # all-in-one home page (sidebar TOC + every chapter on one page)
    (OUT / "User_Guide.html").write_text(
        relativize(guide_page_html()), encoding="utf-8")
    print("built User_Guide.html")

    for key, _label, filename in CHAPTERS:
        target = OUT / filename.replace(".md", ".html")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(relativize(topic_page_html(key)), encoding="utf-8")
        print(f"built {filename.replace('.md', '.html')}")

    (OUT / "Version_History.html").write_text(
        relativize(version_history_page_html()), encoding="utf-8")
    print("built Version_History.html")

    print(f"\nDone -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
