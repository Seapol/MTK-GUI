# Menus Reference

The main menu bar has seven menus in a fixed order:
**File / View / Settings / Tools / Run / Report / Help** (Help is
the rightmost). The bar lives inside the window on every platform
(the native macOS top-of-screen bar is disabled on purpose), and it
is built once - no page, project or window state ever reorders it.
This chapter walks through every entry: what it does and which
dialog it opens. Menu entries that require a permission are noted;
the permission keys themselves are described in chapter
`04_test_workflow.md` (How Permissions Affect the Page).

## File Menu

Project file and account handling.

- **Load Yaml…** - opens the platform file-open dialog and loads a
  project YAML into the whole application (test tables, rails,
  consoles, instrument parameters, channel allocation). The run
  gate blocks any run until a project is loaded. Large plans load
  through a staged chain tracked by a **modal progress dialog**
  (`Loading project…`, stages at 5 % / 25 % / 45 % / 95 % / 100 %);
  the same stages also mirror on the global status bar. Run Control
  and the double-click table editing are disabled until the load
  completes, and a project already loaded is closed automatically
  FIRST (switching projects never blends two test projects). A run
  still active blocks the load with a hint - stop it first. *Dialog:
  file open dialog + progress dialog.*
- **Apply and Save Yaml** - commits the current page state into the
  project YAML model and saves it to the loaded file. Saving a
  project without usable test items asks for confirmation first.
  *Dialog: confirmation box (only when the plan has no test
  items).* Operator accounts without the save permission see the
  entry disabled.
- **Save as Yaml…** - same commit, but writes to a chosen file.
  *Dialog: file save dialog.* Permission-gated like the save above.
- **Close Yaml** - unloads the current project: the ICT / FCT test
  tables clear COMPLETELY (zero rows - no placeholder rows since
  2026-10-15), rails and the Overall Flow clear, the Overall Result
  resets (the Event Log history is kept). *Dialog: confirmation
  box.*
- **Excel** - one submenu holding the four spreadsheet bridges
  (`main_window.py` `file_menu.addMenu("Excel")`):
  - **Export Config Workbook…** - writes the current configuration
    to an `.xlsx` workbook.
  - **Import Traditional ICT Test Plan…** - reads a traditional ICT
    plan sheet into the project.
  - **Import MTK ICT Sheet (Route C)…** - reads an MTK ICT sheet
    (Route C layout) into the project.
  - **Export MTK ICT Sheet (Route C)…** - writes the ICT plan back
    out in the Route C layout.
  All four keep the YAML-build gate, so they are enabled only when
  the current configuration is legitimately editable. The two
  imports additionally need no run in progress; the Route C export
  needs a loaded project whose validation reports no error. The
  entries are re-checked every time the submenu opens, so a stale
  enabled state is impossible. *Dialog: file open / save dialog.*
- **Switch Account…** - opens the login dialog again for an account
  change; switching to Supervisor requires the password
  re-authentication. *Dialog: login window.*
- **Restart GUI** - closes this window with the normal ordered
  cleanup and immediately starts a fresh process with the same
  account and command line. It runs through the SAME guards as Exit:
  a run in progress refuses the restart (the fixture is still
  driving the DUT), and an unsaved configuration asks
  `Discard it and restart?` first. The replacement is launched before
  this process exits, so the desktop never sits with no window, and
  the old process always exits normally - never killed.
- **Exit** - closes the application (ordered resource cleanup).

## View Menu

Look-and-feel of the station.

- **Console Background Color…** - opens a colour picker and applies
  the chosen background to every console pane. Pick pure black to get
  the factory look back - the View menu has no separate reset entry.
  *Dialog: colour picker (QColorDialog).*
- **GUI Theme** - submenu with five exclusive colour schemes:
  `Light`, `Dark`, `Ocean`, `Forest`, `High Contrast`. Selecting one
  restyles the whole application immediately and the choice is
  persisted (restored on the next start). No dialog.

## Settings Menu

Configuration functions - mostly supervisor territory.

- **Operator Permissions…** - supervisor-only. Opens the permission
  matrix where every Operator right is granted or revoked (Save
  YAML, edit ICT / FCT, Product Information, Long Run, serial
  parameters, channels, Equipment configuration, ...). The matrix
  is saved to `config/permissions.json`. *Dialog: Operator
  Permissions window.*
- **Auto-SN (virtual serial, +1 per run)** - checkable toggle. When
  active, the four Product Information fields are disabled and
  filled virtually on every Run (defaults + an auto-incrementing
  serial). No dialog.
- **Serial Number Format Check...** - opens the serial rule editor
  (`prefix` + digit count, either part may stay empty = not
  checked). The rule is applied by the pre-test check before every
  run. *Dialog: Serial Number Format Check window.*
- **Virtual Fault Injection...** - only enabled in Virtual mode
  with a Supervisor account. Opens the fault-injection configuration
  (Virtual Test Fail Ratio 0-100 %, Virtual Equipment Error 0-100
  %). *Dialog: Virtual Fault Injection window.*
- **Report Folders…** - supervisor-only. Chooses the reports root folder
  (**Browse** picks any directory on the machine) and the two sub-folder
  names, default the station `work` folder + `DUT Report` / `Event Report`. Reports
  live under `<root>\<PROJECT>\`, one tree per project; the project folder
  follows the loaded project (`MTKGUI_PROJECT` overrides it) and is shown
  read-only. Saved to `work\report_paths.json`, which survives a package
  upgrade; `MTKGUI_REPORT_HOME` supplies the root only while nothing is
  saved. The resolved paths are previewed live. *Dialog: Report Folders
  window.*
- **Event Log** - submenu with the two exclusive display levels:
  `Simplified` and `Detailed`. `Detailed` shows every event with its
  timestamp; `Simplified` hides the chatty DEBUG lines and keeps the
  ones that matter (verdicts, warnings, errors, important steps).
  Switching applies immediately and is remembered for the next login.
  The session auto-save file in `Event Report` always records every
  line regardless of the level, so switching never loses history.
  On Operator accounts both items are disabled - Operators always get
  `Simplified`.

## Tools Menu

- **Record performance timing (this session)** (checkable) - write the
  full-lifecycle performance timing log (`_performance_timing_<timestamp>.log`
  beside the exe for a package build, under `logs/` for a development
  run). **On by default while the GUI is under development**, and the
  toggle applies **immediately**: the file is created on the first
  line, so you can switch recording on after the window already slowed
  down. `MTK_TIMING=0` in the environment still forces it off for a
  production station.
- **Show Performance Timing Log…** - open the live window on the same
  lines, without leaving the GUI: the header shows whether recording is
  on, the heartbeat threshold and the log path (`Open log file` /
  `Open log folder` are one click away), `Only stalls / slow /
  exceptions` narrows the view, `Recording (applies now)` is the same
  switch as the Tools item, and the view follows the newest line while
  it is scrolled to the bottom. Use it when the GUI **stops
  answering**:
  a freeze of more than `stall_threshold_s` (default 0.40 s) writes a
  `[STALL 1.4s] UI frozen - while yamlbuild: node 02 - build dialog`
  line naming the operation that blocked the window, which is exactly
  the evidence needed to reproduce it. `[SLOW]` marks a single
  operation over 0.35 s; `[EXCEPTION]` marks a crash.
- **FCT Watchdog…** - one application-level stall watchdog value
  applied to the next run (`0` = off; every FCT step then waits its
  own Timeout).

There is **no** instrument batch submenu. Instruments are opened
automatically when you press Run; connect them individually on the
Instruments panel (see chapter `06_instruments.md`).

## Run Menu

The Visual-Studio-style debug entries - the same actions as the
Run Control panel buttons, with the standard shortcuts bound
application-wide. The full behaviour (gates, breakpoints, stepping)
is described in chapter `04_test_workflow.md` (Run Control, Debug
Controls).

- **Run** (`F5`) - start a run, or continue from a paused
  breakpoint. No dialog (the run gates may pop their warnings).
- **Run Without Debug** (`Ctrl+F5`) - run once ignoring every
  breakpoint.
- **Stop** (`Shift+F5`) - abort the current run (teardown rows
  still execute).
- **Restart Run** (`Ctrl+Shift+F5`) - abort, then start fresh.
- **Step** (`F10`) - execute exactly one more workflow node, then
  pause.
- **Step Into** (`F11`) - same granularity, keeps single-step mode
  engaged.
- **Continue** (`Shift+F11`) - leave single-step mode and resume
  full speed.
- **Toggle Breakpoint** (`F9`) - toggle the breakpoint of the
  current row of the focused ICT / FCT table.
- **Clear All Breakpoints** (`Ctrl+Shift+F9`) - remove every
  breakpoint.
- **Run to Cursor** (`Ctrl+F10`) - temporary breakpoint on the
  current row, start / continue, auto-remove when hit.

## Report Menu

Quality and traceability outputs (chapter `11_reports_logs.md`
covers the file formats).

- **Generate Report…** - opens the DUT Report view and exports the
  PDF report: product / batch information, test time, the summary
  of every test result and the complete console log dump. Fixed
  file naming `DUT_[PASS/FAIL]_[Serial#]_[Core ID]_[Project
  Part#]_[Batch#]_[Date]_[Time].pdf`. *Dialog: DUT Report window.*
- **Event Log** - opens the Event Log viewer (the full session log
  with filtering, Error / Warning highlighting and export for
  traceability). *Dialog: Event Log window.*
- **Statistics** - opens the quality statistics view: choose the
  range (day / week / month / year / batch) and read Yield, average
  cycle time, UPH/UPD, CpK and the error ranking. *Dialog:
  Statistics window.*
- **SharePoint Upload...** - opens the SharePoint upload dialog: site
  share link, local folder, real-time sync vs timestamped packaged
  upload, and **Connect & Sign in...** for the real tenant session
  (embedded login window, MFA included; no password is stored). Test
  Connection probes reachability and write permission with that
  session. Virtual mode uses the fake transport. The item is enabled
  for the **Supervisor role only** (M104); the Operator never sees it.
  The upload itself still runs by itself at three moments - at the end
  of a run, when this dialog is opened, and once at startup for
  whatever the previous session left pending. *Dialog: SharePoint
  Upload window.*

## Help Menu

- **User Guide** - renders the all-in-one guide (this document,
  every chapter on one page with a sidebar TOC) into a temporary
  HTML file and opens it in the system web browser.  Rendering runs in
  the background; if it takes longer than 300 ms, the status bar shows
  an indeterminate `Rendering Help` progress bar.  The action is
  disabled until the browser opens, so a double-click cannot start two
  renders.
- **Version History** - renders the release log (releases only, no
  draft entries) the same way: temporary HTML, system browser,
  background render, disabled while opening.
- **About** - opens the About dialog with the version, branch and
  build information (silently degraded when the build metadata is
  unavailable). *Dialog: About window.*

## Permission Quick Map

| Menu entry | Operator default | Permission key |
|---|---|---|
| File > Load Yaml… | available (always allowed by design) | - |
| File > Apply and Save Yaml | disabled | `save_yaml` |
| File > Save as Yaml… | disabled | `save_yaml` |
| Settings > Operator Permissions… | supervisor only | - |
| Settings > Auto-SN | gated | `run_policy_auto_sn` |
| Settings > Serial Number Format Check... | gated | `sn_format_check` |
| Settings > Virtual Fault Injection... | Virtual mode + supervisor only | - |
| Run menu | available (Run / Stop stay available for every role) | run-policy entries follow `run_policy_stop_failure` / `run_policy_stop_short` |
| Tools > FCT Watchdog… | available | `run_policy_stop_failure` / `run_policy_stop_short` |
| Report menu | available | - |
| Help menu | available | - |
