# Windows Build, Deployment and Station Rollout

> **Where this chapter sits:** the operator-free path - build the package on a
> Windows PC, verify it, put it on a station. Nothing here is needed to *use* the
> GUI.
> **Read next:** [SharePoint & Bitbucket](19_sharepoint_and_bitbucket.md) for
> publishing results and mirroring the code.

This chapter is the short path: build the package on a Windows PC, verify it,
and put it on a station. The exhaustive version is `WINDOWS_DEPLOY_EN.md` in the
repository root (revision R4, baseline `v1.0.0.0`); where the two differ, the
current build script, spec and this chapter are the verified path.

Two machines, two jobs:

| Machine | Job | Result |
|---|---|---|
| **Build PC** | clone, install dependencies, package | `dist\MTK_GUI\` |
| **Station** | receive that folder and run production | reports, logs, statistics |

Never build on a station. A station has instruments attached and no toolchain,
and the packaging step needs a quiet machine.

## 1. Build PC prerequisites

| Item | Requirement |
|---|---|
| OS | Windows 11 Pro x64 (validated); Windows 10 x64 minimum |
| Locale | **English** Windows is the validated locale; some parsers accept localized text (for example `关键内容` in `netsh wlan show profile` and `(0% 丢失)` in ping output), but not every tool output is translated |
| Python | 3.12-3.14 with "Add Python to PATH" ticked |
| Git for Windows | clone, pull, tag |
| Disk | SSD, 100 GB free (packaging tree + reports + DAQ CSVs) |
| Display | 1920 x 1080 or wider; the layout assumes at least 1400 px |

## 2. Build it

Keep the checkout on a short local path (for example `C:\work\mtk-gui`); the
packaging tree is deep.

```powershell
mkdir C:\work ; cd C:\work
git clone git@github.com:Seapol/MTK-GUI.git mtk-gui
cd mtk-gui
git checkout develop
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
.\build_windows.ps1
```

`build_windows.ps1` is the single build entry. It runs the iron-rule gate
(`tools\rules_gate.py`), force-stops a running `MTK_GUI.exe` unless you pass
`-KeepRunning`, calls PyInstaller with `MTK_GUI_windows.spec`, then checks the
package: the four factory seeds under `_internal\config\`, no
`_internal\projects\`, the `_internal\assets\` template, and the two shipped
plans plus `design_files\96317` / `design_files\97122` under `examples\` beside
the exe.

The output is `<OutDir>\MTK_GUI\`; the default is `dist\MTK_GUI\` with the exe
at `dist\MTK_GUI\MTK_GUI.exe`. `-OutDir C:\release\v1.9` puts it at
`C:\release\v1.9\MTK_GUI\MTK_GUI.exe`.

The **spec** - not the script - bundles the pieces:

- `tools\iperf3\` into `_internal\tools\iperf3\` (the host-side server);
- `resources\` and `docs\help\` into `_internal\`;
- `examples\` **beside** the exe (outside `_internal`) through
  `scripts\stage_examples.py`, so a fresh station can press Run before it owns a
  project. Do not delete `examples\` from a package.

Calling `pyinstaller MTK_GUI_windows.spec` by hand still works, but it skips the
iron-rule gate and the script's post-build checks; the spec still bundles
iperf3 and stages the examples.

The spec stamps the build: right after `COLLECT` it writes
`<OutDir>\MTK_GUI\_build_version.txt` holding the release version, branch, short
commit and dirty flag, so the packaged exe can name the commit it was built from
(a frozen bundle has no git checkout beside it). The stamp follows PyInstaller's
`DISTPATH`, so it lands in the real output folder for both the default build
and `-OutDir`; no manual restamp is needed.

Every new terminal needs `.venv\Scripts\activate` again; the prompt then shows
`(.venv)`. The spec file is already correct - do not set `upx=True` (Defender
unpacks and scans compressed DLLs on every launch) and never move
`PySide6.QtWebEngineWidgets` / `QtWebEngineCore` into `excludes` (they carry
`QtWebEngineProcess.exe`, without which the SharePoint sign-in window cannot
open).

## 3. Check the build before it leaves the PC

```powershell
Test-Path dist\MTK_GUI\_internal\QtWebEngineProcess.exe   # True
Select-String -Path mtkgui\__init__.py -Pattern '__version__'
git log --oneline -1
(Get-Item dist\MTK_GUI\MTK_GUI.exe).Length
```

`__version__` must equal the release tag you checked out. If it does not, you
built the wrong ref.

```powershell
Get-Content dist\MTK_GUI\_build_version.txt     # {"version": "...", "branch": "develop", "commit": "...", ...}
```

The Event Log on first launch must print
`Build: v1.0.0.0 (develop @ <commit>) (source: file)` - if it says
`(source: static)`, the stamp is missing beside the exe.

Then launch it once:

1. Double-click `dist\MTK_GUI\MTK_GUI.exe` - no console window appears.
2. Log in as **Supervisor**, mode **Virtual**.
3. `File → Load Yaml…` → `examples\ict_96624\S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml`.
4. **Test Work Flow → Run**. Expect `Virtual PASS` with 34 rows and 31 enabled;
   the three disabled `Power Voltage` rows report `Virtual IGNORE`, and the
   `DAQ AI Start` / `DAQ AI End` operation rows report `Done`.
5. Close through the application's own close path; the event log ends with
   `session ended`.

That single run exercises the loader, the sequence engine, the Virtual rack,
the rails chart and the report writer. If it passes, the package is worth
shipping.

## 4. What the package carries, and what an upgrade costs

```
dist\MTK_GUI\MTK_GUI.exe      the program
dist\MTK_GUI\_internal\       every dependency, including QtWebEngineProcess.exe
dist\MTK_GUI\examples\        the shipped plans and design files
dist\MTK_GUI\_build_version.txt  the build stamp
```

| Folder | Contents | Survives an upgrade? |
|---|---|---|
| `_internal\config\` | factory defaults (`permissions.json`, `report_paths.json`, `settings.json`, `rules\base.v2.json`) | replaced with the package |
| `config\` (next to the exe) | the writable copies, seeded on first launch - including `Station_Equipment_config.yaml` | **NO - replaced** |
| `..\work\` | statistics, SharePoint upload history / session state / delta ledgers, Yaml Build state / drafts, SPF index | yes |
| `..\projects\` | the default report root (`<PROJECT>\runs\<run-id>\`) | yes |
| `..\logs\event\` | one event log per GUI session | yes |

**An upgrade is a factory reset for settings.** Permissions, theme, timing
switches, report folders, event-log level and the station file all return to
their defaults in the new `config\`, by design; there is no migration path. Do
not merge or copy an old `config\` into a new build. Project data, reports,
statistics and logs live outside the package and are unaffected.

Close the GUI normally before replacing the folder. If you use
`build_windows.ps1`, its default path force-stops a running `MTK_GUI.exe`; pass
`-KeepRunning` and close it yourself, or exit first. A forced kill mid-run can
leave a partial DAQ CSV.

## 5. Station rollout

1. Copy `dist\MTK_GUI\` into the station root as its `app\` folder, e.g.
   `C:\MTK_Station\app\`. Keep `_internal\` and `examples\` beside the exe. The
   folder name is the site's choice (`app\` in the shipped package,
   `MTK_GUI\` when you copy the build output directly) - what matters is that
   `work\`, `projects\` and `logs\` are its **siblings**, never its children.
2. Create `C:\MTK_Station\work\` (statistics / state) and
   `C:\MTK_Station\projects\` (default report root), or point
   `Settings > Report Folders…` at the site's share. `<station>\logs\event\`
   appears on first launch.
3. Install the instrument stack: Keysight IO Libraries (GPIB for the DAQ973A),
   the USB serial driver of the DUT console (CP210x / FTDI), and the vendor
   tools your FCT rows call. `iperf3` already ships inside the package; `lswifi`
   and the flashing tool come from their vendors.
4. Start the GUI as **Supervisor**, **Real** mode, and open **Equipment**: a
   grey block is not connected, a yellow block is connected but its self-test
   has not passed, and a green block is connected and self-tested. Open the
   block's `Config` window and use `Test Connection` / `Connect` to confirm the
   address and port.

   The Equipment page is shown in chapter 5.

5. Load the station's project plan, check the COM port and the instrument
   address, then run one unit. Only a real PASS on real hardware closes a
   rollout.

Station-side rules that save hours:

- The Supervisor is the only role that configures a station; the operator's
  flow never changes.
- Serial numbers, report folders and the whole SharePoint Center setup are
  station-scoped. The SharePoint setup travels in
  `Station_Equipment_config.yaml`: copying that file to another station carries
  the site link, saved hash pairs, project cards, push scheme and Session
  Check policy. After cloning, change `Remote folder name` on SharePoint
  Center page 1 (or clear it to fall back to the new computer name) so the two
  stations upload into separate `<Remote folder name>/<Core ID>/` trees.
  Reuse the same report-folder conventions across stations of one line so
  reports stay comparable.
- One GUI session per package folder. Two copies launched from the same folder
  fight over `logs\` and the report outbox.

## 6. When it does not work

| Symptom | Cause | Fix |
|---|---|---|
| `python` opens the Microsoft Store | PATH entry missing | reinstall Python with "Add Python to PATH", or disable the Store alias |
| exe starts slowly, Defender scans it | UPX compression enabled | build with `upx=False` (the shipped spec already is) |
| SharePoint sign-in window never appears | `QtWebEngineProcess.exe` missing from `_internal\` | rebuild without touching the QtWebEngine hiddenimports |
| Build fails on a locked folder | the GUI is still running | exit normally, or use `-KeepRunning` and close it first |
| Real-mode run reports "instrument not connected" | the block's connection was never opened | open `Config`, fix the address/port, press `Connect` / `Test Connection` |
| DAQ reads 0.001 V on every rail | PSU output off or setpoints missing | set the PSU voltage / current in **04 · Station Resources** (or the Equipment PSU window); a missing value is an Error by design |
| Event Log says `(source: static)` | the build stamp is missing beside the exe | rerun `python scripts\build_stamp.py <package folder>` |

## 7. Where the reference material lives

- `WINDOWS_DEPLOY_EN.md` - the exhaustive build and station guide, kept in the
  repository (R4 baseline; the current scripts and this chapter win on
  differences).
- `examples/ict_96624/` - a complete ICT plan plus its README.
- `examples/fct_frdm_imx93/` - the FCT plan that passed on the bench.
- `docs/help/19_sharepoint_and_bitbucket.md` - publishing results and sharing
  code.
