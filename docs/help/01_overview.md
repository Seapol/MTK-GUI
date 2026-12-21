# Overview

> **Where this chapter sits:** no page of the GUI opens it by itself - it is
> the map you read once, before touching anything.
> **Read next:** [Getting Started](02_getting_started.md) for the first real
> session, then the chapter for the page you are about to use.

MTK GUI (Manufacturing Test Kit) is the manufacturing-test front end for one
board family on one station. It covers the whole production flow:

    ICT -> [Flash FAT firmware] -> FCT -> [Flash OOBE firmware]

| Stage | What the GUI does | Verdict comes from |
|---|---|---|
| ICT | fixture interlocks, R-GND shorts, power-on, rail capture, DC voltage, clocks, control IO | measured value against the plan's limit |
| Flash FAT (optional) | launches the flashing job | pass / fail keyword in the output, or an operator confirm |
| FCT | drives the console / external GUI, reads the DUT back | pass / fail keyword in the output, or an operator confirm |
| Flash OOBE (optional) | same dual path as Flash FAT | as above |

The two flash stages only appear when the project says the board is **not**
pre-flashed - see [Test Work Flow](04_test_workflow.md).

## Main window

The window is titled `MTK - Manufacturing Test Kit` and is one vertical
splitter with three regions:

- **Top** - the common area, identical on every tab: Product Information,
  Run Control, Overall Flow, Overall Result.
- **Middle** - the tabbed workspace: three fixed-width (220 px) light-blue
  tabs `Test Work Flow`, `Equipment`, `Yaml Build`, using the same palette
  as the ICT / FCT stage tabs.
- **Bottom** - the Event Log pane (four text rows; the header toggle expands
  or collapses it).

The splitter between regions can be dragged, but no region collapses to zero:
the Event Log and the status bar are permanent and keep a hard vertical floor.

![Main window on the Test Work Flow tab](images/02_test_workflow.png)

### Common area, top to bottom

- **Product Information** - `Product Part#`, `Core ID` (4-10 digits),
  `Batch#` and `700 HW Rev` are read-only for every role; the project YAML
  (or Design Input 01 for `700 HW Rev`) is their only editing entrance.
  `Serial Number` is the single per-unit manual input (uppercase letters,
  digits and `-`, e.g. `FS1234567890` or `FRDM-IMX93-1104`).
- **Run Control** - `Run` / `Stop` (swap enabled state while a run is in
  flight), plus `Long Run` (repeat the whole cycle 1..999 times) and
  `Interval` (pause between cycles, 0.5..99 s in 0.5 s steps).
- **Overall Flow** - the loaded `Project File`, the two `Stop policy`
  checkboxes (`Stop if failure`, `Stop if any R-GND short`) and one compact
  stage table (`#`, `Stage`, `EN`, `Status`, `Duration (s)`). The `EN` column
  is a read-only indicator (`✓` and bold when on) driven by the project YAML,
  not a control on this page.
- **Overall Result** - the accumulated verdict of the current run.

![Overall Flow with the EN gates](images/10_overall_flow.png)

### Tabs

- **Test Work Flow** - the run page. A vertical tab strip on the left holds
  the two judged stages: `ICT` (ICT test cases) and `FCT` (FCT test cases).
  The supporting panes open from buttons inside their stage as non-modal
  popups: `DAQ` (Power Rails capture) in ICT and `Console` (serial / SSH
  consoles) in FCT. The page header carries the `Test Case Viewer` checkbox
  and `Help`.
- **Equipment** - the rack editor: host PC, instruments, fixture and DUT
  blocks. Click a block to configure or connect it; the `Fixture type:`
  dropdown chooses `ATE` or `Manual` for the station.
- **Yaml Build** - the authoring page: a seven-node flow (01 Design Input to
  07 Apply & Save); each node opens its own dialog, and the read-only
  release YAML preview lives on node 07. The page `Help` button and a
  fixed-width `Handle Draft` menu button sit above the flow (the draft menu
  is grey while no YAML or a Release YAML is loaded, and highlighted for a
  loaded Draft).

![Equipment page](images/03_equipment.png)

![Yaml Build page](images/04_yaml_build.png)

### Event Log and status bar

The bottom pane is the Event Log: one `YYYY-MM-DD HH:MM:SS` stamp per line,
PASS / FAIL / Error coloured, auto-scrolling, right-click `Copy` / `Clear` /
`Save as…`. Independently of the pane, every session appends to one file
`<station root>/logs/event/event_<PROJECT>_<yyyyMMddTHHmmss>.log`, flushed line
by line from startup to exit.

The status bar, left to right: the `GUI version:` build label (the single
release version `mtkgui.__version__` - develop commits never change it),
Role and Mode badges, `User: <os-login-name>`, the inline Help progress bar
(visible only while a render takes longer than 300 ms), the global progress
bar (`Idle` when nothing runs, 0-100% with elapsed time while a run is in
flight), and on the right the `Shopfloor:` LED (SharePoint upload state) and
the current date. Instrument connection states are shown on the Equipment
page, not in the status bar.

## Where Help lives

Two mechanisms, both point at this same guide:

- **Help menu** - `User Guide`, `Version History`, `About`.
- **Page Help buttons** - the `Test Work Flow` page header opens
  [Test Work Flow](04_test_workflow.md), and its `Console` pane header opens
  [Console](10_console.md); the `Equipment` station action bar opens
  [Station Equipment](07_station_equipment.md); the `Yaml Build` page header
  opens [Yaml Build Page](09_yaml_build.md). The seven Yaml Build node
  dialogs carry their own `?` button, which opens the matching `steps/` page.

## Roles

| Role | Can do | Cannot do |
|---|---|---|
| Supervisor | everything, including YAML saving and every editor | - |
| Operator | run tests; connect / disconnect instruments (always allowed) | anything not explicitly granted per key under `Settings > Operator Permissions…` |

The permission keys are listed once, in
[Audit & Security](12_audit_security.md#permission-keys); the grant set is
persisted in `config/permissions.json`.

## Modes

- **Real** - the default; everything drives the physical station.
- **Virtual** - supervisor-only rehearsal of the **ICT instrument
  measurements** (plus `Settings > Virtual Fault Injection...`). Virtual
  instruments come up connected shortly after the GUI starts. ICT results are
  prefixed `Virtual PASS` / `Virtual FAIL`; FCT always runs on real hardware,
  so its results are plain `PASS` / `FAIL`.

Virtual mode is unlocked only for a Supervisor account with the correct
password; it is a per-login choice. Details and the fault-injection matrix are
in [Test Work Flow](04_test_workflow.md#virtual-mode).

## Fixture types

The fixture type is a station setting, not a login choice. Choose it on the
**Equipment** page with the `Fixture type:` dropdown; the value is stored in
the station configuration (apply with `Apply Save Station Config` on the
station action bar) and restored on the next launch.

- **ATE** - production baseline: the GUI configures fixture hardware, IO
  control and fixture-linked test entries.
- **Manual** - bench debug: fixture hardware configuration, IO control and
  fixture-linked entries are globally disabled; the operator does everything by
  hand.

Whenever a blocked fixture or IO entry is used in Manual mode, the GUI shows:

    Manual Fixture mode: no automatic IO control.
    Perform all fixture actions and hardware operations manually.

## Chapter map

The guide is split by the page you are looking at, so each chapter can be read
alone:

- **02 Getting Started** - install, log in, first run, themes, window memory.
- **03 Menus Reference** - every menu item and shortcut, in menu order.
- **04 Test Work Flow** - the run page end to end.
- **05 Equipment Page**, **06 Instruments**, **07 Station Equipment** - the
  rack and the things bolted to it.
- **08 Hardware BoM** - the fixture / probe-board baseline the plan assumes.
- **09 Yaml Build Page** - the seven nodes, the gate order, the preview.
- **10 Console**, **11 Reports & Logs**, **12 Audit & Security**,
  **13 Case Editor & Configuration** - the surrounding tools.
- **14 FAQ**, **17 Tips & Troubleshooting** - problem -> answer.
- **15 / 16 Example builds** - one ICT case and one FCT case, walked through
  click by click on real boards.
- **18 Windows Build, Deployment and Station Rollout**, **19 Publishing
  Results** - getting the exe onto a station and the results back out.
- **steps/01..07** - the per-node help pages the `?` buttons open.
- **ref/20..28** - dense reference tables (operations, step types, FCT
  operation, console, message, transfer, external GUI, Wi-Fi, Bluetooth).