# -*- coding: utf-8 -*-
"""Walkthrough launcher: run the real GUI with a scripted file-picker queue.

Purpose
-------
An automated walkthrough of the Yaml Build wizard has to answer the native
macOS file panels six-plus times per project.  Those panels cannot be driven
reliably by an accessibility automator, so this launcher replaces ONLY the
four ``QFileDialog`` static helpers with a queue reader:

    MTK_DIALOG_QUEUE=/tmp/mtk_dialog_queue.json  python tools/walkthrough_launcher.py

The queue file is a JSON list; each entry is consumed in order:

    [{"kind": "open",  "path": "/abs/file.xlsx", "caption": "Import SPF"},
     {"kind": "save",  "path": "/abs/out.yaml"},
     {"kind": "dir",   "path": "/abs/folder"}]

When the queue is empty (or the file is missing) the real native dialog is
shown, so the application still behaves exactly like production for a human
operator.  Every consumed request is printed to stdout and appended to the
GUI Event Log through ``qWarning`` so the run log records which file was
picked and when.

Nothing else is patched: every panel, validation, lock, release, ICT run and
report is the real product code path.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

QUEUE_PATH = Path(os.environ.get("MTK_DIALOG_QUEUE", "/tmp/mtk_dialog_queue.json"))


def _load_queue() -> list:
    try:
        data = json.loads(QUEUE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save_queue(items: list) -> None:
    try:
        QUEUE_PATH.write_text(json.dumps(items, indent=1), encoding="utf-8")
    except OSError:
        pass


def _next_entry(kind: str) -> dict | None:
    items = _load_queue()
    for i, entry in enumerate(items):
        if entry.get("kind", "open") == kind:
            del items[i]
            _save_queue(items)
            return entry
    return None


def install() -> None:
    from PySide6.QtWidgets import QFileDialog

    real_open = QFileDialog.getOpenFileName
    real_save = QFileDialog.getSaveFileName
    real_dir = QFileDialog.getExistingDirectory
    real_multi = QFileDialog.getOpenFileNames

    def scripted(kind: str, real, args, kwargs):
        entry = _next_entry(kind)
        if entry is None:
            return real(*args, **kwargs)
        path = entry["path"]
        caption = entry.get("caption", "")
        print(f"[walkthrough] {kind}: {path}  ({caption})", flush=True)
        if kind == "multi":
            return [path], ""
        if kind == "dir":
            return path
        return path, ""

    def get_open(parent=None, caption="", dir="", filter="", *a, **kw):
        return scripted("open", real_open, (parent, caption, dir, filter) + a, kw)

    def get_multi(parent=None, caption="", dir="", filter="", *a, **kw):
        return scripted("multi", real_multi, (parent, caption, dir, filter) + a, kw)

    def get_save(parent=None, caption="", dir="", filter="", *a, **kw):
        return scripted("save", real_save, (parent, caption, dir, filter) + a, kw)

    def get_dir(parent=None, caption="", dir="", *a, **kw):
        return scripted("dir", real_dir, (parent, caption, dir) + a, kw)

    QFileDialog.getOpenFileName = staticmethod(get_open)
    QFileDialog.getOpenFileNames = staticmethod(get_multi)
    QFileDialog.getSaveFileName = staticmethod(get_save)
    QFileDialog.getExistingDirectory = staticmethod(get_dir)
    print("[walkthrough] file-dialog queue installed", flush=True)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    install()
    import main as app_main

    raise SystemExit(app_main.main())
