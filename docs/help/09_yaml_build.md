# Yaml Build Page

## Overview

### Why this page exists

Yaml Build turns a product's design data and the station's resources into
one validated, repeatable test plan. The seven nodes make that assembly
explicit: each node owns one decision, and the next node can only open
after the previous decision is locked.

The page carries a `Help` button at its top right (this chapter); each node window has its own `?` button for that node's step page.

The page is for **configuration**, not for running the DUT. It produces the
project YAML that Test Work Flow later loads and executes.

### What you can do here

- Create a project from an Allegro SPF + NET + BOM, a traditional ICT Excel
  workbook, or an MTK ICT sheet.
- Classify ICT nets as Power, SE Clock, GND or Other, and record their
  test points and nominal values.
- Build a firmware list for CLI flashing or a third-party Flash GUI.
- Assign the station's power source, instrument channels, clock resources,
  rail-capture channels, Wi-Fi path and console resources.
- Build the ICT sequence with its limits, timeout, Not test state and
  standard operations.
- Build the FCT sequence from console, message, transfer, ExternalGui and
  RF steps.
- Validate the completed plan and write the project YAML.
- Export the MTK ICT Excel workbook for review.

![The seven-node Yaml Build flow](images/04_yaml_build.png)

### Node window controls

Every node opens in its own window with the same footer:

- `← Back` returns to the previous node without locking the current one.
- `Lock & Next  →` validates the node and opens the next node.
- `Save Draft` writes the current edits to a draft; it does not lock the
  node or produce the final YAML.
- `Exit` closes Yaml Build; unsaved edits trigger
  `Draft NOT saved: <reason>` and the window stays open.
- There is no Maximize control; node windows are fixed-size dialogs.

### Resume a saved draft (M187)

When the selected project has an unfinished draft, the page shows the
strip `Draft found for this project` with `Continue draft` and
`Start new`. The strip is 66 px high so it never pushes the node cards
out of the window. Draft state lives in `state/yamlbuild_state.json`;
it is not stored in the `config/` directory.

### Who does what

| Role | Responsibility on this page |
|---|---|
| **Supervisor / test engineer** | Opens Yaml Build, edits every node, locks each node, resolves Review findings, writes the YAML on node 07. Only a Supervisor account can enter Yaml Build. |
| **Operator** | Has no Yaml Build entry. May edit the Equipment page within the permissions granted there. Runs the saved plan in Test Work Flow and reads the result. The Operator cannot change the sequence, limits, timeout or Not test state. |
| **Supervisor at run time** | May change the temporary Not test state in Test Work Flow while the run is Idle. That state is not written back to YAML. |

### The seven-node flow

| Node | Owns | Produces |
|---|---|---|
| 01 Design Input | Product identity, ICT route, FCT scope | The project shell and the inputs every later node reads |
| 02 Parse nets for ICT | Net class, test point, nominal value, POWER IN | The classified net tables |
| 03 Firmware Config | Flash method and flash parameters | The ordered firmware list |
| 04 Station Resources | Which station resource carries which net | The resource assignment and rail capture plan |
| 05 Build ICT Test Sequence | ICT rows, limits, timeout, Not test | The executable ICT sequence |
| 06 Build FCT Test Sequence | FCT rows and console judges | The executable FCT sequence |
| 07 Apply & Save | Validation and the YAML write | The project YAML and optional ICT workbook |

Nodes 02 and 03 are parallel branches after 01; nodes 05 and 06 are
parallel branches after 04. A project that enables only one branch skips
the other. The flow is drawn left to right, but the real successor depends
on the ICT / FCT switches set on node 01.

## Node 01 - Design Input

### What it does

Node 01 names the project and decides what kind of project it is. It
records the five product fields, selects one ICT input route, imports the
route's files, and enables the FCT test types. Every later node reads these
values, so node 01 is the only place where the project scope is decided.

The five product fields are `Product Part #`, `Core ID`, `FSW Revision`,
`700 HW Revision` and `Batch #`. At least one of ICT / FCT must be enabled.

### Example

```text
Product Part #   A-96624
Core ID         96624
FSW Revision    A
700 HW Revision B
Batch #         EVT (Proto-1)

ICT route:      SPF + NET + BoM
Files:          demo.spf, demo.net, demo.bom

FCT:            Linux DUT
Test types:     Console, Firmware, Wi-Fi, Bluetooth
```

Press `Import SPF…`, `Import NET…` and `Import BOM…` in that order, then
enable the FCT types. `Lock & Next →` validates the fields, imports the
Route A netlist and opens node 02.

### Before you lock

- At least one of ICT / FCT is enabled.
- The required product fields are filled and `Batch #` is not empty.
- The selected route has its files: all three Route A files, the Route B
  workbook, or the Route C sheet.
- For Route B, the workbook contains the required `STATIC IMPEDANCE TEST`,
  `VOLTAGE MEASUREMENTS` and `FREQUENCY MEASUREMENTS` blocks, plus the
  test-point and `Nominal` columns.

### If the node refuses

- `At least one of ICT / FCT must be enabled` - turn one block back on.
- `Product Part # is required` (or `Core ID`, `FSW Revision`,
  `700 HW Revision`) - fill the named field.
- `Batch # is required` - enter the lot name.
- `SPF, NET and BoM are all required` - import the missing Route A file.
- `Route B workbook rejected` - fix the workbook structure or columns.
- `ICT Excel Spreadsheet is required` / `MTK ICT Excel Sheet is required`
  - import the workbook for the selected route.

## Node 02 - Parse nets for ICT

### What it does

Node 02 classifies the ICT nets into **Power**, **SE Clock**, **GND** and
**Other**. It also records the test point, the nominal voltage or frequency,
the evidence source and the operator's `POWER IN` declaration.

Node 02 does **not** own limits. Limits, impedance thresholds and test
methods belong to node 05. On Route B and Route C, node 02 is a read-only
preview: there is no `Parse nets` action, no Other table and no Auto-sort.

### Example

A Route A project might show:

```text
Power table
VDD_1V8    P3    TP12    1.800    J60.1
VDD_3V3    P4    TP18    3.300    J60.2

Clock / GND table
CLK_32K    SE Clock    TP21    32.768
GND        GND         TP5     -

Other table
PCIE_TX0   Other       -
```

Move a net between tables with its `Category` dropdown. A missing `POWER
IN` or `Test Point` produces a warning, but it does not block `Lock &
Next`. `Parse nets` is only needed when the NET file changed outside the
tool.

Node 02 feeds node 04's resource assignment and node 05's nominal values.
It does not automatically refill an existing node 05 sequence. If node 04
changes after node 05 was imported, node 05 must be cleared and imported
again.

### Before you lock

- Read the summary line and confirm the Power, SE Clock, GND and Other
  counts.
- Check the Power rows for a test point and a `POWER IN` declaration.
- Confirm the clock and GND rows have their nominal or an intentional blank.
- On Route B / Route C, do not expect Parse or Auto-sort; the tables are
  read-only previews.

### If the node refuses

- `Parse failed: …` - the netlist could not be read. Re-import the NET file
  on node 01, then press `Parse nets` again.
- A red `NOM?` or `REVIEW` status is a warning to inspect, not a lock
  failure. The operator confirms the value manually.

## Node 03 - Firmware Config

### What it does

Node 03 builds an ordered list of firmware flash items. It only configures
the flash method and its parameters; node 06 places the items in the FCT
sequence and the FCT run executes them.

Two methods are supported: a `CLI command` with a working directory and a
pass / fail keyword pair, or a third-party `Flash GUI` executable. A
non-empty `Operator message · Go / Stop` asks the operator to confirm before
the flash starts.

### Example - CLI

```text
Name              FAT image
Method            CLI command
Working Directory C:\MTK\frdm-imx93\flash
Command           flash_tool.exe --image fat.bin
Pass keyword      PASS
Fail keyword      FAIL
CLI idle timeout  60
```

### Example - Flash GUI

```text
Name              OOBE image
Method            Flash GUI
Working Directory C:\MTK\frdm-imx93\oobe
Tool path         C:\MTK\frdm-imx93\oobe\flash_gui.exe
Arguments         --image oobe.bin
Operator message  Connect the DUT, then press Go.
```

`Add to list` moves the item to the left list. The list order is node 06's
default insertion order. One item becomes one flash row in node 06; no
separate `Message.gostop` row is generated.

### Before you lock

- Every CLI item has a working directory, a command and its keywords.
- Every GUI item has a working directory and a tool path.
- A `Test this step` failure is advisory: the item may still be added, but
  it may not run in FCT.
- No items is legal: FCT then runs without flashing.

## Node 04 - Station Resources

### What it does

Node 04 assigns the project's nets and rails to the station that will run
them. Station capability is read-only: the instrument rack, fixture, module
channels and bench peripherals come from the Equipment page and
`Station_Equipment_config.yaml`. The project assignment is editable here.

Node 04 does **not** own test limits and does **not** own `Not test`.
Nominal voltage and frequency are read-only values passed down from node
02; node 05 may change them later. `Not test` belongs only to node 05.

### Example

```text
Power source:      PSU
PSU voltage:       5.0 V
PSU current limit: 2.0 A

Power net:         VDD_1V8
Test point:        TP12
Nominal:           1.800 V   (read-only, from node 02)
Channel:           daqm908a_1:12

Clock net:         CLK_32K
Test point:        TP21
Nominal:           32.768 kHz (read-only, from node 02)
Resource:          daqm907a:totalizer

Rail:              VDD_1V8
Nominal:           1.800 V
AI channel:        U2355A AI01
Order:             1
```

`Refresh from Station` re-reads the station file. If the station lacks a
resource the plan needs, the red requirements strip lists the missing item;
saving is not blocked, but Test Work Flow preflight will refuse to start
with the same list.

### Before you lock

- A power source is selected.
- Every power and clock row has a channel or resource.
- Adapter power has the fixture relay or both prompts.
- Rail rows have a unique AI channel.
- `Check availability` is information only; it is not a completion gate.

### If the node refuses

- `Not complete: power-on source not selected` - pick the source in
  `POWER`.
- `Not complete: <n> power nets not allocated` / `Not complete: <n> clock
  nets not allocated` - assign the missing channels or resources.
- `Not complete: adapter power needs the fixture relay or a prompt` - set
  the relay channel or both prompts.
- `Not complete: fixture port address malformed` - use a valid DAQM port
  address such as `301` or `302`.

## Node 05 - Build ICT Test Sequence

### What it does

Node 05 authors the executable ICT sequence. It starts from the resources
assigned on node 04 and the nominal values supplied by node 02. The table
uses six fixed blocks: `SETUP`, `OHM`, `POWER`, `DCV`, `CLK` and
`TEARDOWN`.

- `Import Nets` is available only when the table is completely empty and
  node 04 has at least one power net. It inserts the measurement rows and
  the default control template. It is a one-shot action: after a successful
  import it stays grey until `Clear Sequence` empties the table.
- `Clear Sequence` asks for confirmation, clears the whole table and
  re-enables `Import Nets`. It discards manual limits, timeout, Not test
  and row order.
- Measurement rows (`R-GND`, power voltage, clock) come from node 04 and
  cannot be added, deleted or moved to another block.
- Control rows (`Init`, `Fixture`, `DAQ`, `Power`, `Reset`) may be deleted
  and may be moved between blocks. Their default order is a template, not a
  hard rule.
- The default template is placed by block: `SETUP` holds `Init Instruments`
  and `Fixture Ready`; `POWER` holds the inlet prompt, `DAQ AI Start`,
  `Power On DUT`, `DAQ AI End` and the booted prompt; `TEARDOWN` holds
  `Power Off DUT` and `Reset Instruments`. The set is adaptive: a PSU supply
  still gets `Power On DUT` / `Power Off DUT`, while an adapter supply uses
  `MessageGoStop` for the inlet prompt.

### Standard operations

Use the `Add standard operation` menu for one of the four supported
operations:

- `Delay` - wait for a fixed time.
- `MessageOK` - show an information message with an OK button.
- `MessageYesNo` - ask a Yes / No question.
- `MessageGoStop` - show the operator Go / Stop prompt.

The default template uses `MessageGoStop` for adapter power prompts and
`MessageYesNo` for confirmation prompts; `MessageOK` is added manually
when needed. A standard operation is inserted inside the currently selected
block and stays block-local.

### Limits, Nominal and Review

- The `Nominal` column starts from node 02, passes through node 04 read-only,
  and may be changed on node 05. The YAML keeps the last value written on
  node 05; it is not written back to node 02 or node 04.
- `R-GND` limits default to `V_PSU / I_limit` when node 04 has both values;
  with no usable PSU data the default is 30.000 Ω.
- Voltage limits default to ±0.1 % of the nominal. Clock limits default to
  ±50 ppm of the nominal. A manual limit is kept when the nominal changes
  later and the row is marked `Review`.
- Clock values use **kHz** in the UI, the YAML and the engine. All clock
  limits are stored and shown in kHz.
- A row may have a lower limit only, an upper limit only, or neither. With
  neither side set, a successful reading is PASS. A missing nominal or
  limit does not block `Lock & Next`.

### Timeout and Not test

- An empty `Timeout` means **wait indefinitely**. The engine receives an
  explicit `0`; it does not fall back to 30 seconds.
- Every row, including control rows and standard operations, has a
  `Not test` checkbox. Checking it skips that row only; it does not
  disable other rows and does not raise a warning.
- `Not test` is stored in YAML. It survives save, reload and reopening
  node 05.
- If every row is marked `Not test`, there is no executable step and
  `Lock & Next` is blocked. If at least one row remains executable, the
  lock is allowed.

### Example

```text
[SETUP]
1  Init Instruments      Control           -          -          -                   -                   -        -       [ ]
2  Fixture Ready         Control           -          -          -                   -                   -        -       [ ]

[OHM]
3  R-GND VDD_1V8         R-GND             TP12       -          min 30.000 Ω        daqm908a_1:12       1000 ms  -       [ ]

[POWER]
4  MessageGoStop         Standard Op       -          -          12 V inlet          -                   -        -       [ ]
5  DAQ AI Start          Control           -          -          -                   daqm908a_1:12       -        -       [ ]
6  Power On DUT          Control           -          -          -                   psu                  -        -       [ ]
7  DAQ AI End            Control           -          -          -                   daqm908a_1:12       -        -       [ ]
8  MessageYesNo          Standard Op       -          -          DUT booted?         -                   -        -       [x]

[DCV]
9  VDD_1V8               Power Voltage     TP12       1.800 V    1.798 - 1.802 V     daqm908a_1:12       1000 ms  -       [ ]

[CLK]
10 CLK_32K               Clock             TP21       32.768 kHz 32.766 - 32.770 kHz daqm907a:totalizer  1000 ms  -       [ ]

[TEARDOWN]
11 Power Off DUT         Control           -          -          -                   psu                  -        -       [ ]
12 Reset Instruments     Control           -          -          -                   -                   -        -       [ ]
```

The exact instrument spelling comes from node 04. The example is a small
excerpt; the real table has all power, voltage and clock rows, and the
default template has nine control operations. Row 8 is marked `Not test`
to show that a standard operation can be skipped without affecting the
rows around it.

### Before you lock

- At least one row is still executable; the sequence is not entirely
  `Not test`.
- Every measurement row belongs to its own block and has not been deleted.
- Control rows are in an order that makes sense for the fixture; the
  default order is only a suggestion.
- Voltage limits are inside the expected range and clock limits are in kHz.
- `Review` rows have been inspected and confirmed.

### If the node refuses

- `Import Nets` is grey - the table is not empty, or node 04 has no power
  net. Clear the table or go back to node 04 / node 02.
- `Lock & Next` is blocked with all rows `Not test` - leave at least one
  row executable.
- A measurement row is missing - use `Clear Sequence`, then `Import Nets`
  again; measurement rows cannot be added manually.
- A row is in the wrong block - move only a control row; measurement rows
  stay in `OHM`, `DCV` or `CLK`.

## Node 06 - Build FCT Test Sequence

### What it does

Node 06 authors the FCT sequence. It carries message tests (console Wait
→ Send → Capture with a Pass / Fail verdict), firmware flash rows from
node 03, transfer rows, ExternalGui rows and RF rows (Wi-Fi / Bluetooth).

A new row gets only the minimum routing skeleton for its type. It never
gets an invented command, keyword, SSID or threshold; the engineer supplies
the evidence.

### Example

```text
Name          Boot prompt
Type          Console.serial
Channel       ser1
Wait for      login:
Send          root
Expect pass   #
Expect fail   Login incorrect
Stop on fail  off
```

For a firmware row, select the node 03 item and choose `Slot` (`fat` or
`oobe`) and `Flash mode`. The flash row keeps the GUI path empty; the
runtime resolves the HOST PC Flash Tool Path from the Equipment page.

### Run variables

Node 06 shows a read-only `Run variables` table built from the Node 04
Station Resource. The values are frozen at the first FCT step of a run
and are never written into the project YAML. Use `{{name}}` in a console
command, transfer path, prompt, flash command or RF JSON; `Copy
{{variable}}` copies the token, and `Insert into command` places it at
the cursor in the selected editor. The table masks passwords. Unknown
tokens are refused by `Lock & Next`. Per-DUT dynamic values (a MAC /
Bluetooth address read from each board) are not in this table yet; they
need the future preflight variable step.

The full 21-name table, source rules and step examples are in
`06 · Build FCT Test Sequence`, section `Run variables (read-only)`. Typical
names: `{{host_ip}}`, `{{ssid}}`, `{{password}}`, `{{bt_name}}`,
`{{dut_ssh_ip}}`, `{{dut_ssh_user}}` and `{{ser1_port}}`. The SER
port tokens come from the Test Work Flow Console tab and are runtime-only;
select the COM port before starting the run.

### Before you lock

- Every Capture-enabled console row names at least one of `Expect pass` /
  `Expect fail`.
- A Wait-only or Send-only row is a structure step; it ends as `DONE` and
  never claims `PASS`.
- A fail-only capture uses the Capture timeout as its end; it returns
  `PASS` only when the unwanted message never appears.
- Duplicate non-firmware step names are refused; firmware names may repeat.
- A Console.serial or Console.ssh row has a channel.

### If the node refuses

- `step name must not be empty` - name the selected step.
- `duplicate step names in the sequence` - rename one of the two
  non-firmware steps.
- `step '<name>': Console.cli requires a command` - fill `Command`.
- `step '<name>': ExternalGui.flash requires params.slot in ('fat',
  'oobe')` - choose `fat` or `oobe`.
- `step '<name>': capture requires Expect pass / Expect fail` - add
  evidence, or disable Capture for a structure step.
- A console row without a channel is refused; choose `ser1`, `ser2`,
  `ssh1`, … in the Channel column.

## Node 07 - Apply & Save

### What it does

Node 07 is the release gate, not a seventh lock. It confirms nodes 01-06
read-only, derives the plan scope from node 01, and writes the formal
release YAML. It is the only place a release is produced, and only a
release can be run by Test Work Flow.

The panel shows one row per node (`VALID · LOCKED`, `NOT LOCKED`, or a
greyed `SKIPPED` row outside the scope), `N / M required nodes valid +
locked`, the release preview, the release revision, the release file and
the MTK ICT sheet path. The state line is `EMPTY`, `UNRELEASED` or
`RELEASED`.

Required nodes follow the scope: 01 and 04 always; 02 and 05 for ICT; 03
and 06 for FCT. A locked node already passed its own checks, so 07 does
not re-run them - it only checks the locks, the model validation and the
release name.

### The release file

```text
<Part#>_<CoreID>_<Batch>_HW-<hw>_SW-<sw>_rev-<revision>.yaml
```

`EVT (Proto-1)` becomes `EVT-Proto-1` in the file name only - the YAML
keeps the original batch text. Underscores and spaces become dashes
because `_` separates the fields. A Draft keeps its old
`..._rev_1.0.0_Draft.yaml` name.

The document carries `plan.kind: release`, `locked: true`, and the six
release fields `scope`, `batch`, `hw_version`, `sw_version`, `released_at`
and `nodes_locked`. `final` is gone, and `Draft` never appears in a
release file.

If the target already exists, the overwrite question must be answered
`Yes`; `No` writes nothing and the operator raises the release revision
instead. Nothing is bumped automatically.

### Scope and re-locking

Unlocking an upstream node drops node 07 back to `UNRELEASED` and unlocks
the nodes that depend on it. Re-locking the upstream node does **not**
re-lock the downstream ones: each is locked by hand, and that lock is its
check. A node that no longer passes its own check means the plan must be
rebuilt from node 01.

### Export the MTK ICT workbook

The export is a post-release action: it stays disabled until the plan is
`RELEASED`, and it is disabled when the plan has no ICT block. The
workbook is `MTK_ICT_<CoreID>_<Product#>_<revHW>_rev-<revision>.xlsx` with
four sheets: `Info`, `R-GND`, `Voltage` and `Clock`.

A net with missing nominal or limits keeps its row with blank cells;
missing limits mean one-sided or no-criterion checks on import. The
workbook carries a structure fingerprint: sheet names, headers and net
rows must match the release export. Only nominal values and limits may be
edited - power nets are added or removed in Yaml Build, then exported
again.

### Example

```text
Plan scope: Full · ICT + FCT  (from 01)
6 / 6 required nodes valid + locked
Release file: C:\MTK\config\MTK12345_96317_MP-Production_HW-A_SW-1.2.3_rev-1.0.0.yaml
State: RELEASED · rev-1.0.0
```

### If the node refuses

- `... is not locked - open it, check it and lock it there` - an upstream
  node is still open.
- `Validation: <n> error(s)` - the findings are listed under the preview;
  fix them in the named node.
- `Writing <name>: <reason>` / `Loading <name> back: <reason>` - the file
  could not be written or did not reload as the same plan.
- `Release the plan in 07 before exporting the sheet` - the MTK ICT export
  is not released yet.

### Go to Test Workflow

After a release, the button loads the written YAML through the normal
loader and switches to Test Work Flow. The page then offers `Start` for
that run; a Draft file is refused there with `This YAML is a Draft`.

## After you finish

Node 07 closes the loop that node 01 opened: the product identity and
design inputs have become one validated project YAML. The next step is
**Test Work Flow**: load the YAML, let an Operator run it, and read the
report. The Yaml Build page is not used during the run.

Keep these rules in mind:

- A runnable YAML is written only by node 07's `Release`. Nodes 01-06
  edit the model; `Save Draft` never produces a runnable file.
- A YAML from an older format is rejected; rebuild it with the current
  version instead of hand-editing it.
- Changing an upstream node unlocks the nodes that depend on it. Recheck
  node 05 or node 06 after such a change.
- Node 04 never stores `Not test`; node 05 does. The runtime Not test state
  in Test Work Flow is temporary and is not written back to YAML.
- ICT uses Ω, V and kHz everywhere: display, YAML, thresholds and results.
- Neither ICT nor FCT generates general-purpose I/O test rows.
- An Operator cannot open Yaml Build or change a saved plan. A Supervisor
  may change the runtime Not test state only while the run is Idle.
