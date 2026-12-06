# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the macOS build (onedir + .app, windowed).

Run from the project root:
    .venv/bin/pyinstaller --noconfirm MTK_GUI.spec

Bundled data (M162 §4.2 - the app must ship its own data, not just code):

* config/permissions.json          -> _internal/config   (factory seed)
* config/report_paths.json         -> _internal/config   (factory seed)
* config/settings.json             -> _internal/config   (factory seed)
* config/rules/base.v2.json        -> _internal/config   (factory seed)
* resources (logo / version.json / tones/*.wav)
                                   -> _internal/resources
* assets (templates / drivers / precheck / resources)
                                   -> _internal/assets     (master copy)
* docs/help (guide chapters, images, version history)
                                   -> _internal/docs/help
* examples (the demo YAMLs: fct_frdm_imx93, ict_96624)
                                   -> _internal/examples
* projects/FRDM-IMX93/assets_FRDM-IMX93 (the board asset scripts)
                                   -> _internal/projects/FRDM-IMX93/assets_FRDM-IMX93

Hidden imports mirror the Windows spec so the frozen app keeps working:
QtWebEngine (SharePoint sign-in), QtMultimedia (BT Tone wav preview) and the
macOS keyring backend (credentials layer).
"""
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = []
hiddenimports += collect_submodules('serial')
hiddenimports += [
    'PySide6.QtWebEngineWidgets',
    'PySide6.QtWebEngineCore',
    'PySide6.QtMultimedia',
    'keyring.backends.macOS',
]

datas = [
    ('config/permissions.json', 'config'),
    ('config/report_paths.json', 'config'),
    ('config/settings.json', 'config'),
    ('config/command_library.json', 'config'),
    ('config/rules', 'config/rules'),
    ('resources', 'resources'),
    ('assets', 'assets'),
    ('docs/help', 'docs/help'),
    ('examples', 'examples'),
    ('projects/FRDM-IMX93/assets_FRDM-IMX93',
     'projects/FRDM-IMX93/assets_FRDM-IMX93'),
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

# Run-artifact guard (same as the Windows spec): real-board runs drop
# fat_result.json, _run_work/ and reports/ into the example/project tree and
# Python writes __pycache__/*.pyc - runtime products that must never ship.
def _is_run_artifact(dest: str) -> bool:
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
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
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
app = BUNDLE(
    coll,
    name='MTK_GUI.app',
    icon='resources/app_icon.icns',
    bundle_identifier='com.mtk.gui',
)
