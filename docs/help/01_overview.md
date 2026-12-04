# Overview

MTK GUI (Manufacturing Test Kit) is a cross-platform manufacturing test
tool covering the complete production flow:

    ICT -> [Flash FAT firmware] -> FCT -> [Flash OOBE firmware]

- **ICT** (In-Circuit Test): fixture interlocks, R-GND shorts,
  power-on, power-rails capture, DC voltage, clocks, control IO
  (U2355A DIO Read / Write operations).
- **Flash FAT** *(optional - skipped when the board ships pre-flashed)*:
  factory acceptance firmware, flashed by a third-party GUI (operator
  confirm) or a CLI (automatic keyword parse).
- **FCT** (Functional Test): message testing - the verdict comes from
  Pass/Success vs Fail/Error keywords in the channel output, an
  operator dialog, or a CLI result.
- **Flash OOBE** *(optional - skipped when the board ships
  pre-flashed)*: out-of-box-experience firmware, same dual path.

The Test Work Flow page renders the whole flow as one table; the
Yaml Build page (seven nodes: 01 design input to 07 apply & save) authors
the project.

## Main Window Layout

The main window is titled `MTK - Manufacturing Test Kit` and is built
from three horizontal regions stacked in a vertical splitter:

- **Top** - the common area (Product Information, Run Control,
  Overall Flow, Overall Result), shared by every tab.
- **Middle** - the tabbed workspace with three pages
  (`Test Work Flow`, `Equipment`, `Yaml Build`).
- **Bottom** - the Event Log pane.

The splitter handle between the regions lets you resize them, but no
pane can ever collapse to zero: the Event Log and the status bar are
permanent system UI and keep a hard vertical floor.

![Test Work Flow page](images/02_test_workflow.png)

### Menu Bar

The menu bar has a fixed order that never changes:
`File / View / Settings / Tools / Run / Report / Help` (Help is always
the rightmost menu).

- **File**: `Load Yaml…` (Ctrl+O), `Save Yaml (current file)` (Ctrl+S),
  `Save Yaml As… (current file)` (Ctrl+Shift+S), `Close Yaml`, the
  `Excel` submenu (export config workbook, import traditional ICT plan,
  import / export the MTK ICT Sheet), `Switch Account…`,
  `Restart GUI`, `Exit`.
- **View**: `Console Background Color…`, `Reset Background (Black)`,
  and the `GUI Theme` submenu (Light / Dark / Ocean / Forest /
  High Contrast, application-wide).
- **Settings**: `Operator Permissions…` (supervisor only),
  `Auto-SN` (checkable), `Serial Number Format Check...`,
  `Virtual Fault Injection...` (Virtual mode only),
  `Report Folders…`, and the `Event Log` submenu (Simplified /
  Detailed).
- **Tools**: `Record performance timing (this session)` (on by default
  during development), `Show Performance Timing Log…` (live timing view,
  use it when the GUI freezes) and `FCT Watchdog…`. Instruments are
  opened automatically when you press Run; connect them individually on
  the Instruments panel.
- **Run**: Visual Studio style shortcuts - Run (F5),
  Run Without Debug (Ctrl+F5), Stop (Shift+F5),
  Restart (Ctrl+Shift+F5), Step (F10), Step Into (F11),
  Continue (Shift+F11), Toggle Breakpoint (F9),
  Clear Breakpoints (Ctrl+Shift+F9), Run to Cursor (Ctrl+F10).
- **Report**: `DUT Report` (Ctrl+Shift+D), `Event Log Folder…`
  (Ctrl+Shift+E), `Statistics` (Ctrl+Shift+T), `SharePoint Upload…`
  (Supervisor only).
- **Help**: `User Guide`, `Version History`, `About` - the first two
  open this guide and the release log from inside the application.

**Note:** On macOS the menu bar is rendered inside the window on
purpose (the native top-of-screen menu bar is disabled), so the menus
look and behave the same on Windows and macOS.

### Top Common Area

Four groups are pulled out of the Test Work Flow page and stay visible
above the tabs on every page:

- **Product Information**: `Product Part#`, `Core ID` and `Batch#`
  are 100 percent YAML-driven and read-only for every role (the
  project YAML file is the only editing entrance). `Serial Number`
  is the single per-unit manual input (format: 2 letters + digits,
  e.g. `FS1234567890`).
- **Run Control**: the primary `Run` and `Stop` buttons (idle: Run
  enabled, Stop disabled; running: swapped), plus `Long Run`
  (repeat the whole cycle 1..999 times) and `Interval`
  (pause between cycles, 0.5..99 s in 0.5 s steps).
- **Overall Flow**: the whole ICT -> [Flash FAT] -> FCT -> [Flash
  OOBE] sequence as one table (the flash stages appear only when the
  board is not pre-flashed); each stage has an `EN` checkbox to
  enable / disable it.

![Overall Flow](images/10_overall_flow.png)

- **Overall Result**: the accumulated verdict of the current run.

### Tabs (Workspace)

Three pages cover the complete workflow:

- **Test Work Flow** - the run page. Upper row: the ICT Test Cases
  table and the Power Rails capture pane; lower row: the FCT Test
  Cases table beside the multi serial/SSH console.
- **Equipment** - the rack-ATE instrument editor: add, configure,
  connect, disconnect and test the instruments of the station.
- **Yaml Build** - the project authoring page: a seven-node flow band
  (01 design input to 07 apply & save) where each tile opens its own
  dialog, plus the read-only YAML preview and the two save buttons on
  node 07. There is no separate Channel Allocation tab any more - the
  Power / Clock / Control IO tables live inside node 05.

![Equipment page](images/03_equipment.png)

![Yaml Build page](images/04_yaml_build.png)

### Event Log

The bottom pane is the central **Event Log** (renamed from the former
Test Log and moved out of the Test Work Flow page):

- Every entry carries a date-time stamp; PASS, FAIL and Error
  verdicts are highlighted in their own colors so matching lines are
  easy to find.
- The pane auto-scrolls as new lines arrive.
- Right-click opens `Copy` / `Clear` / `Save as…`.
- Each GUI session also auto-saves one log file under the `event/`
  directory (`event/event_YYYYMMDD_HHMMSS.log`, one file from
  startup to exit, flushed line by line).

### Status Bar

The status bar is a flat row, left to right:

- `GUI version: vX.Y.Z.xxxx` (from `resources/version.json`).
- **Role** and **Mode** badges (colored, bold; refreshed by
  `File > Switch Account…`).
- `User: <os-login-name>`.
- A global progress bar: shows `Idle` when no task runs, live
  0-100 percent while running, fills full and auto-resets when the
  job finishes. Long-running stages (project load, net parse, auto
  channel allocation) additionally show a **modal progress dialog**
  that mirrors the same stages.
- Instrument connection LEDs: `DAQM`
  (DAQ973A + 2x DAQM908A + DAQM907A), `DAQ` (U2355A),
  `PSU` (N5747A) - green connected, gray disconnected, red error.
- The current date (far right).

## Roles: Supervisor and Operator

Two accounts share one GUI:

- **Supervisor** - full access: every menu, every editor, YAML
  saving. The supervisor password lives only in the application
  source; it never appears in the UI or any document.
- **Operator** - runs tests and may always connect / disconnect
  instruments, but every other right is granted per key by the
  supervisor via `Settings > Operator Permissions…`. The grant set
  is persisted in `config/permissions.json`.

The permission keys the supervisor can toggle:

    save_yaml              Save YAML (Apply and Save / Save as)
    edit_yaml_build        Edit Yaml Build page (YAML config editor)
    edit_ict               Edit ICT test cases (double-click rows)
    edit_fct               Edit FCT test cases (double-click rows)
    edit_run_control       Edit Long Run / Interval
    toggle_stages          Enable / disable ICT / FCT stages (EN)
    edit_serial_params     Configure serial / SSH channel parameters
    manage_channels        Add / Remove console channels
    equipment_config       Open Equipment page configuration windows
    sn_format_check        Serial Number Format Check (Settings)
    run_policy_stop_failure  Run Policy: Stop if failure
    run_policy_stop_short    Run Policy: Stop if any R-GND short
    run_policy_auto_sn       Run Policy: Auto-SN (virtual serial, +1)

**Note:** Connecting and disconnecting instruments is always allowed
for operators and is intentionally not a permission key.

**Note:** Operators without the stage-toggle right still see the `EN`
checkboxes in Overall Flow, but they are grayed out (not clickable).

## Modes: Real and Virtual

- **Real** - the default. Every action drives the physical station:
  instruments, fixture IO and the DUT.
- **Virtual** - a supervisor-only simulation of the **ICT instrument
  measurements**, including fault injection
  (`Settings > Virtual Fault Injection...`). In Virtual mode the
  simulated instruments come up connected shortly after the GUI
  starts, so the ICT flow can be rehearsed without any hardware.

**Warning:** Virtual mode is unlocked only when the Account is
Supervisor AND the correct password is entered; ordinary accounts are
locked on Real mode forever.

**Note:** even in Virtual mode, **FCT always runs on real hardware**
(real DUT + Host PC Wi-Fi/Bluetooth + Wi-Fi router). ICT results show
`Virtual PASS` / `Virtual FAIL` (yellow-green / orange-red); FCT
results are always plain `PASS` / `FAIL` (green / red). The Overall
verdict carries the Virtual prefix only when virtualised ICT results
contributed; a notice pops up once per Virtual login.

## Fixture Types: ATE and Manual

- **ATE** - the production fixture baseline: the GUI automates
  fixture hardware configuration, IO control and fixture-linked test
  entries.
- **Manual** - bench manual debug: fixture hardware configuration,
  IO control and fixture-linked entries are globally disabled and all
  fixture / hardware actions are done by the user by hand.

**Note:** The fixture choice is made per login and is NOT persisted -
a restart always returns to the ATE baseline.

**Note:** After a Manual login (and again whenever a blocked fixture
or IO entry is used) the GUI shows the notice:

    当前为Manual Fixture模式，无IO资源自动控制权限，
    所有夹具动作、硬件操作需由用户手动自行操作

which means: this is Manual Fixture mode, there is no automatic IO
resource control; all fixture movements and hardware operations must
be performed manually by the user.

## User Guide Chapters

- **Chapter 1 - Overview** (this file): product positioning, main
  window layout, roles, modes and fixture types.
- **Chapter 2 - Getting Started**: installation, the login dialog,
  a suggested first-run sequence, Event Log basics, themes and
  window geometry memory.
- **Chapter 3 - Menus Reference**: every menu, shortcut and dialog
  entry, in the fixed `File / View / Settings / Tools / Run / Report /
  Help` order.
- **Chapter 4 - Test Work Flow**: the ICT and FCT tables, Run Control,
  the rails capture pane and the overall flow.
- **Chapter 5 - Equipment Page**: the rack editor - add, configure,
  connect and test the instruments of the station.
- **Chapter 6 - Instruments**: the instrument reference - roles,
  channels, connection strings and test-connection behavior.
- **Chapter 7 - Station Equipment**: station peripherals (Wi-Fi, BT,
  router, debug probe, media converter, display, audio, SD card, USB stick)
  and how they are declared and reached.
- **Chapter 8 - Hardware BoM**: the fixture / probe-board BoM, the star
  ground topology and the rack wiring the plan assumes.
- **Chapter 9 - Yaml Build Page**: the seven-node flow (Design Input,
  Parse nets for ICT, Firmware Config, Station Resources, Build ICT,
  Build FCT, Apply & Save), the gate order, the per-node dialogs and the
  read-only YAML preview.
- **Chapter 10 - Console**: the serial / SSH console panel, the pop-out
  window, the Linux command helper, Tab completion and the send row.
- **Chapter 11 - Reports & Logs**: DUT / batch reports, statistics and
  the auto-saved session log files.
- **Chapter 12 - Audit & Security**: roles, operator permissions,
  credentials, the audit trail and the OS keyring.
- **Chapter 13 - Case Editor & Configuration**: test-case editing,
  YAML schema limits and the project configuration files.
- **Chapter 14 - FAQ / Troubleshooting**: common problems and their
  solutions.
- **Chapter 15 - Example Build of ICT Test Case** and **Chapter 16 -
  Example Build of FCT Test Case**: two end-to-end walkthroughs on real
  boards.
- **Chapter 17 - Tips & Troubleshooting**: practical shortcuts, themes,
  window / pane sizing and deeper diagnosis.
- **Chapter 18 - Windows Build, Deployment and Station Rollout** and
  **Chapter 19 - Publishing Results: SharePoint Upload and the
  Bitbucket Mirror**: packaging the exe, rolling it onto a station, and
  publishing reports and code outward.
