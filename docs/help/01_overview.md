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
- **Middle** - the tabbed workspace: `Test Work Flow`, `Equipment`,
  `Yaml Build`.
- **Bottom** - the Event Log pane.

The splitter between regions can be dragged, but no region collapses to zero:
the Event Log and the status bar are permanent and keep a hard vertical floor.

![Main window on the Test Work Flow tab](images/02_test_workflow.png)

### Common area, top to bottom

- **Product Information** - `Product Part#`, `Core ID`, `Batch#` are read-only
  for every role; the project YAML is their only editing entrance.
  `Serial Number` is the single per-unit manual input (2 letters + digits,
  e.g. `FS1234567890`).
- **Run Control** - `Run` / `Stop` (swap enabled state while a run is in
  flight), plus `Long Run` (repeat the whole cycle 1..999 times) and
  `Interval` (pause between cycles, 0.5..99 s in 0.5 s steps).
- **Overall Flow** - the whole stage sequence as one table, one `EN` checkbox
  per stage. Operators without the `toggle_stages` permission see the boxes
  greyed out.
- **Overall Result** - the accumulated verdict of the current run.

![Overall Flow with the EN gates](images/10_overall_flow.png)

### Tabs

- **Test Work Flow** - the run page: ICT test cases + Power Rails capture on
  top, FCT test cases + console underneath.
- **Equipment** - the rack editor: add, configure, connect, disconnect and
  test the instruments of this station.
- **Yaml Build** - the authoring page: a seven-node band (01 design input to
  07 apply & save); each tile opens its own dialog, and the read-only YAML
  preview plus the save buttons live on node 07.

![Equipment page](images/03_equipment.png)

![Yaml Build page](images/04_yaml_build.png)

### Event Log and status bar

The bottom pane is the Event Log: one `YYYY-MM-DD HH:MM:SS` stamp per line,
PASS / FAIL / Error coloured, auto-scrolling, right-click `Copy` / `Clear` /
`Save as…`. Independently of the pane, every session appends to one file
`<station root>/logs/event/event_<PROJECT>_<yyyyMMddTHHmmss>.log`, flushed line
by line from startup to exit.

The status bar, left to right: `GUI version: v1.0.0.0` (the single release
version `mtkgui.__version__` - develop commits never change it), Role and Mode
badges, `User: <os-login-name>`, one global progress bar
(`Idle` when nothing runs), three instrument LEDs (`DAQM` = DAQ973A + 2x
DAQM908A + DAQM907A, `DAQ` = U2355A, `PSU` = N5747A: green connected, grey
disconnected, red error), and the current date.

## Where Help lives

Two mechanisms, both point at this same guide:

- **Help menu** - `User Guide`, `Version History`, `About`.
- **Page Help buttons** - the Test Work Flow, Yaml Build, Reports, Audit,
  Case Editor and Configuration pages each carry a Help button in the page
  header that opens the chapter describing that page. On the **Equipment**
  page the Help button sits on the station action bar instead, and opens
  [Station Equipment](07_station_equipment.md) because that is the page the
  action bar belongs to. The seven Yaml Build node dialogs carry their own
  `?` button, which opens the matching `steps/` page.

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

- **ATE** - production baseline: the GUI configures fixture hardware, IO
  control and fixture-linked test entries.
- **Manual** - bench debug: fixture hardware configuration, IO control and
  fixture-linked entries are globally disabled; the operator does everything by
  hand.

The choice is made per login and is **not** persisted - a restart returns to
ATE. After a Manual login, and again whenever a blocked fixture or IO entry is
used, the GUI shows:

    当前为Manual Fixture模式，无IO资源自动控制权限，
    所有夹具动作、硬件操作需由用户手动自行操作

(this is Manual Fixture mode; there is no automatic IO resource control, all
fixture movements and hardware operations must be done by the user.)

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
