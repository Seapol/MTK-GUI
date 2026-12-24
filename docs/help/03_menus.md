# Menus Reference

> **Where this chapter sits:** the application menu bar, available on every
> page.
> **Read next:** the chapter for the page an entry opens - each entry below
> names it.

The menu bar has seven menus in a fixed order:
**File / View / Settings / Tools / Run / Report / Help**, Help always rightmost.
It is built once at startup - no page, project or window state reorders it -
and on macOS it is rendered inside the window on purpose (the native
top-of-screen bar is disabled), so the menus look and behave identically on
Windows and macOS.

This chapter covers text only: the entries and where they lead. Menu popups are
native popups outside the widget tree, so the guide cannot screenshot them -
everything you need is in the tables below.

## File

Project file and account handling.

| Entry | Shortcut | What it does | Permission |
|---|---|---|---|
| **Load Yaml…** | Ctrl+O | loads a project YAML into the whole application: test tables, rails, consoles, instrument parameters, channel allocation | none (always allowed) |
| **Save Yaml (current file)** | Ctrl+S | commits the page state into the project YAML and writes the loaded file; with no current file yet it behaves like Save As | `save_yaml` |
| **Save Yaml As… (current file)** | Ctrl+Shift+S | same commit, but you choose the file | `save_yaml` |
| **Close Yaml** | - | unloads the project: test tables clear completely (zero rows), rails and Overall Flow clear, Overall Result resets, the Event Log history is kept; refused while a run is active, and an unsaved configuration asks `Discard it?` first. Without the right the entry stays enabled and a `Permission` dialog refuses the action | `edit_yaml_build` |
| **Excel** ▸ | - | four spreadsheet bridges, gated and re-checked every time the submenu opens | see below |
| **Switch Account…** | - | reopens the login dialog; switching to Supervisor re-authenticates, and a Supervisor → Operator switch closes the current project | none |
| **Restart GUI** | - | closes this window with the ordered cleanup and starts a fresh process with the same account and command line; a run in progress refuses, unsaved configuration asks `Discard it and restart?` first; the replacement starts before this process exits, and the old process always exits normally | none |
| **Exit** | - | closes the application with the ordered resource cleanup | none |

Loading a large plan runs a staged chain tracked by a modal progress dialog
(`Loading project…`, stages at 5 % closing the previous project / 25 % reading
the file / 45 % applying it / 70 % station compatibility / 95 % Yaml Build
refresh / 100 % done) which also mirrors on the status-bar progress bar. Run
Control and double-click table editing stay disabled until the load finishes, a
project already loaded is closed first (switching projects never blends two
plans), and a run still active blocks the load with a hint - stop it first.

The **Excel** submenu holds exactly four entries:

- **Export Config Workbook…** - writes the current configuration to an `.xlsx`
  workbook; needs a loaded project.
- **Import Traditional ICT Test Plan…** - reads a traditional ICT plan sheet
  into the project.
- **Import MTK ICT Sheet (Route C)…** - reads an MTK ICT sheet (Route C
  layout) into the project.
- **Export MTK ICT Sheet (Route C)…** - writes the ICT plan back out in the
  Route C layout; needs a loaded project whose validation reports no error.

All four need the YAML-build right (`edit_yaml_build`, Supervisor always). The
two imports additionally need no run in progress; the two exports are read-only
and stay available during a run. The `Excel` submenu title itself always opens -
the gating is re-applied to the four entries every time it opens, so an
Operator sees the submenu with all four entries greyed out.

## View

| Entry | What it does |
|---|---|
| **Console Background Color…** | colour picker (`QColorDialog`) that applies the chosen background to every console pane; pure black gives the factory look back - there is no separate reset entry |
| **GUI Theme** ▸ | five exclusive themes: `Light`, `Dark`, `Ocean`, `Forest`, `High Contrast`; restyles the whole application immediately and is persisted |

## Settings

| Entry | Who | What it does |
|---|---|---|
| **Operator Permissions…** | Supervisor only | the permission matrix for Operator accounts; saved to `config/permissions.json` ([Audit & Security](12_audit_security.md#permission-keys)) |
| **Auto-SN (virtual serial, +1 per run)** | per key `run_policy_auto_sn` | checkable; disables the four Product Information fields and fills them virtually on every Run (defaults + an auto-incrementing serial) |
| **Serial Number Format Check...** | per key `sn_format_check` | serial rule editor (`prefix` + digit count, either part may stay empty = that part is not checked), applied by the pre-test check before every run |
| **Virtual Fault Injection...** | Supervisor + Virtual mode | fault-injection configuration (Virtual Test Fail Ratio 0-100 %, Virtual Equipment Error 0-100 %); disabled everywhere else |
| **Report Folders…** | Supervisor only | the reports root plus the DUT sub-folder name (default `runs`); saved to `config/report_paths.json`, which survives a package upgrade; `MTKGUI_REPORT_HOME` supplies the root only while nothing is saved; the project folder is read-only and the resolved paths preview live |
| **Event Log** ▸ | Operators get `Simplified` only | `Simplified` hides the chatty DEBUG lines, `Detailed` shows every event with its timestamp; applies immediately and is remembered for the next login; the session auto-save file always records every line regardless of the level |

Reports live under `<root>/<PROJECT>/`, one tree per project; the project
folder follows the loaded project (`MTKGUI_PROJECT` overrides it) and is shown
read-only in the dialog.

## Tools

| Entry | What it does |
|---|---|
| **Record performance timing (this session)** | checkable, on by default while the GUI is under development; toggling applies immediately - the file is created on the first line, so recording can be switched on after the window already slowed down; the log is `_performance_timing_<timestamp>.log` beside the exe for a package build, under `logs/` for a development run; `MTK_TIMING=0` forces it off for a production station |
| **Show Performance Timing Log…** | the live window on the same lines: whether recording is on, the heartbeat threshold and log path (`Open log file` / `Open log folder` / `Export Markdown…`), an `Only stalls / slow / exceptions` filter, the same `Recording (applies now)` switch; a UI freeze longer than `stall_threshold_s` (default 0.40 s) writes `[STALL 1.4s] UI frozen - while yamlbuild: node 02 - build dialog`, naming the operation that blocked the window; `[SLOW]` marks a single operation over 0.35 s, `[EXCEPTION]` a crash |
| **FCT Watchdog…** | one application-level stall watchdog applied to the next run (`0` = off; every FCT step then waits its own Timeout) |

There is deliberately **no** instrument batch submenu. Instruments are opened
automatically when you press Run - connect them individually on the Equipment
page ([Equipment Page](05_equipment.md)).

## Run

Visual-Studio-style debug entries. They are the same `QAction`s as the Run
Control buttons, so the shortcuts work application-wide; behaviour and gates
are in [Test Work Flow](04_test_workflow.md#run-control).

| Entry | Shortcut | What it does |
|---|---|---|
| **Start / Continue Run** | F5 | start the run, or continue from the paused breakpoint |
| **Run Without Debug** | Ctrl+F5 | run once, ignoring every breakpoint |
| **Stop Run** | Shift+F5 | abort the current run (teardown rows still execute) |
| **Restart Run** | Ctrl+Shift+F5 | abort, then start fresh |
| **Step Over (Single Node Run)** | F10 | execute exactly one more workflow node, then pause |
| **Step Into** | F11 | same single-node granularity as Step Over - the engine steps whole workflow nodes |
| **Step Out** | Shift+F11 | leave single-step mode and resume full speed |
| **Toggle Breakpoint** | F9 | toggle the breakpoint of the current row of the focused ICT / FCT table |
| **Clear All Breakpoints** | Ctrl+Shift+F9 | remove every breakpoint |
| **Run to Cursor** | Ctrl+F10 | temporary breakpoint on the current row, start / continue, auto-removed when hit |

## Report

| Entry | Shortcut | What it does |
|---|---|---|
| **DUT Report** | Ctrl+Shift+D | opens the folder where the automatic DUT reports (PDF + MES CSV) land - `<reports root>/<PROJECT>/runs`; a saved `DUT Report` value is read as `runs`. The PDF is written by the run, see [Reports & Logs](11_reports_logs.md) |
| **Event Log Folder…** | Ctrl+Shift+E | opens the folder holding the session `event_*.log` files |
| **Statistics** | Ctrl+Shift+T | the quality statistics dashboard: Overview cards (Total Units / Passed / Failed / Yield % / Avg Cycle Time / UPH), the yield and cycle-time charts, the failure-classification pie, the Cp / CpK table and the run-history table; the `Data source:` switch picks `Session (current run state)` or `History (saved runs)` |
| **SharePoint Upload…** | - | Supervisor only: opens the SharePoint Center dashboard (session state, report period, KPI cards, volume/speed charts, pack efficiency, top projects, recent incidents with date + time), with `Config` entering page 1 Connection (saved site links, editable `Remote folder name`, FedAuth/rtFa with `Edit…` full-value editor, **Connect & Sign in…**, Test Connection) and page 2 Local Folder & Push (per-Core-ID project cards, real-time / daily / weekly Delta ZIP push, Session Check). Everything is saved into the station config with `Save to station config`; no password is stored; Virtual mode uses the fake transport. The upload also runs at run end and once at startup for anything the previous session left pending ([Publishing Results](19_sharepoint_and_bitbucket.md)) |

## Help

| Entry | What it does |
|---|---|
| **User Guide** | renders this guide (every chapter on one page with a sidebar TOC) into a temporary HTML file and opens it in the system browser; the render runs in the background and shows an indeterminate `Rendering Help …` progress bar if it takes longer than 300 ms; the entry stays disabled for the duration of the render, so a double-click cannot start two renders |
| **Version History** | same path for the release log ([Version History](version_history.md)) |
| **About** | version, branch and build information; degrades silently when the build metadata is unavailable |

## Permission quick map

| Entry | Operator default | Permission key |
|---|---|---|
| File > Load Yaml… | available (always allowed by design) | - |
| File > Save Yaml / Save Yaml As… | disabled | `save_yaml` |
| File > Close Yaml | entry stays enabled; clicking opens a `Permission` dialog and the project is not closed | `edit_yaml_build` |
| File > Excel ▸ | submenu opens; all four entries disabled | `edit_yaml_build` |
| Settings > Operator Permissions… | hidden (supervisor only) | - |
| Settings > Auto-SN | disabled | `run_policy_auto_sn` |
| Settings > Serial Number Format Check... | disabled | `sn_format_check` |
| Settings > Virtual Fault Injection... | disabled (not Virtual + Supervisor) | - |
| Settings > Report Folders… | disabled (supervisor only) | - |
| Settings > Event Log ▸ | both entries disabled, `Simplified` forced | - |
| Run menu | available; Run / Stop / Restart stay available for every role | single-step and breakpoint entries need a loaded plan |
| Report > SharePoint Upload… | disabled (supervisor only) | - |
| Help menu | available | - |
