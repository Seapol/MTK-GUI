# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Windows build (onedir, windowed).

Run on a Windows machine:
    pyinstaller --noconfirm MTK_GUI_windows.spec

Bundled data:

* config/permissions.json          -> _internal/config   (factory seed)
* config/report_paths.json         -> _internal/config   (factory seed)
* config/settings.json             -> _internal/config   (factory seed)
* config/rules/base.v2.json        -> _internal/config   (factory seed)
* resources (logo / version.json)  -> _internal/resources
* docs/help (guide chapters, images, version history)
                                   -> _internal/docs/help
* assets (templates / drivers / precheck / resources)
                                   -> _internal/assets     (master copy)

v2/C3: _internal/config holds FACTORY DEFAULTS only.  On first launch
mtkgui.app_paths.ensure_config() copies them into the WRITABLE
``config/`` folder next to MTK_GUI.exe, which is where every runtime
setting lives.  A package upgrade replaces that folder, so all local
settings return to factory defaults (by design, no migration).
There is no ``_internal/projects`` and no ``projects/`` in the repo:
per-project data is runtime data under the work dir.

In a frozen onedir bundle the mtkgui modules live in _internal/, so
the bundled folders land where app_paths.factory_config_dir() reads
them (``<_MEIPASS>/config``).  help_content.py resolves HELP_ROOT
through sys._MEIPASS, i.e. the same _internal/ folder, so Help >
User Guide is not empty on the deployment.
resolve_tenant_base() (mtkgui/gui/shell.py) picks the workspace as:
MTKGUI_TENANT_BASE env -> the station work dir.
"""

import importlib.util
import os
import pathlib

from PyInstaller.utils.hooks import collect_submodules

hiddenimports = []
hiddenimports += collect_submodules('serial')
# QtWebEngine (M13): the SharePoint sign-in window creates
# QWebEngineProfile / QWebEnginePage / QWebEngineView at runtime, so the
# WebEngine modules must be traced into the frozen bundle.  The PySide6
# PyInstaller hook then collects the QtWebEngine binaries
# (QtWebEngineProcess.exe helper, qtwebengine_* resources) and plugins.
# QtWebEngineQuick is not used by this widgets-only app.
hiddenimports += [
    'PySide6.QtWebEngineWidgets',
    'PySide6.QtWebEngineCore',
]
# QtMultimedia (M45): the BT Tone editor previews the wav locally
# (QMediaPlayer / QAudioOutput / QAudioBufferOutput).  The PySide6 hook
# then collects the multimedia plugins + the ffmpeg media backend so the
# packaged exe can play wav on Windows.
hiddenimports += [
    'PySide6.QtMultimedia',
]
# Credentials layer (mtkgui/engine/credentials.py): the OS keyring backend
# must be traced explicitly, otherwise a frozen build raises
# CredentialUnavailable when a channel/login stores its password.
hiddenimports += ['keyring.backends.Windows']

datas = [
    ('config/permissions.json', 'config'),
    ('config/report_paths.json', 'config'),
    ('config/settings.json', 'config'),
    ('config/command_library.json', 'config'),
    ('config/rules', 'config/rules'),
    ('resources', 'resources'),
    # M46: the project-assets TEMPLATE ships inside _internal/assets.
    ('assets', 'assets'),
    # M216: the host-side iperf3 server ships with the package so a
    # station needs no separate download / PATH setup.
    ('tools/iperf3', 'tools/iperf3'),
    ('docs/help', 'docs/help'),
]

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

# Run-artifact guard (spec audit fix): real-board runs drop fat_result.json
# (and other .json dumps) plus the _run_work/ and reports/ run folders into
# the example tree, and Python writes __pycache__/*.pyc into projects.
# Those are gitignored runtime products that must never ship in the Windows
# package, so drop them from the collected TOC here as a safety net on top
# of the source-tree cleanup.  PyInstaller 6 TOC entries are
# (dest_name, src_name, typecode), so the bundle-relative path is d[0].


def _is_run_artifact(dest: str) -> bool:
    """True for bundle-relative paths that are runtime products, never
    source material."""
    low = dest.replace("\\", "/")
    return (low.endswith(".pyc")
            or "/__pycache__/" in low
            or "/_run_work/" in low
            or "/reports/" in low
            or low.endswith("fat_result.json")
            or low.endswith("fat.log"))


a.datas = [d for d in a.datas if not _is_run_artifact(d[0])]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MTK_GUI',
    icon='resources/app_icon.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,              # UPX slows every start under Defender scanning
    console=False,          # GUI app: no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='MTK_GUI',
)

# ---------------------------------------------------------------------------
# Build stamp (user direction 2026-11-25): a frozen bundle has no git
# checkout, so bake the build facts beside the exe and the Event Log line
# reads "Build: v1.0.0.0 (develop @ 13908ca) (source: file)" instead of
# the bare "source: static".
# ---------------------------------------------------------------------------
_stamp_spec = importlib.util.spec_from_file_location(
    "build_stamp", os.path.join(os.getcwd(), "scripts", "build_stamp.py"))
_stamp = importlib.util.module_from_spec(_stamp_spec)
_stamp_spec.loader.exec_module(_stamp)
_stamp.write_stamp(pathlib.Path(DISTPATH) / "MTK_GUI")

# ---------------------------------------------------------------------------
# Examples (M254h): stage `examples/` BESIDE the exe (outside `_internal`),
# so the shipped release plans and design files open from the dist folder
# without a manual copy.  Uses PyInstaller's DISTPATH (honours --distpath).
# ---------------------------------------------------------------------------
_stage_spec = importlib.util.spec_from_file_location(
    "stage_examples", os.path.join(os.getcwd(), "scripts", "stage_examples.py"))
_stage = importlib.util.module_from_spec(_stage_spec)
_stage_spec.loader.exec_module(_stage)
_stage.stage_examples(pathlib.Path("examples"),
                      pathlib.Path(DISTPATH) / "MTK_GUI" / "examples")
