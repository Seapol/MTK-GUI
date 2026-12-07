# Yaml Build Page

The **Yaml Build** tab is where a test project is authored. It renders
one horizontal flow of seven nodes; clicking a node opens its panel in
its own dialog:

```text
01 Design Input -> (02 Parse nets for ICT  ||  03 Firmware Config)
-> 04 Station Resources
-> (05 Build ICT Test Sequence  || 06 Build FCT Test Sequence)
-> 07 Apply & Save
```

The bar is linear because a bar can only run left to right: the two
parallel pairs (02/03 and 05/06) are drawn in sequence. Gating follows
that diagram - both members of a pair must be locked before the next
node opens. Nodes the project's ICT / FCT selection switches off stay
grey and open read-only, so what they hold can still be audited.

The page carries the flowchart only. There is no YAML preview pane, no
in-page footer and no export strip: the YAML is written by the padlock on
node 07 and by the File menu.

![The seven-node Yaml Build flow](images/04_yaml_build.png)

A loaded project also shows what a capacity-limited plan looks like on
stage 07: the shipped `examples/ict_96624` plan has 82 power nets against
the 80-point front end and 692 parsed Control-IO candidates against the
24 DIO lines, and node 07 reports it (`+668 over capacity`,
`validation: NOK (incomplete rows)`) instead of dropping the extra nets
quietly.

## How the nodes behave

- **Left-click a node** to open its dialog. Each dialog validates its own
  fields: invalid input keeps the dialog open with the reason, and a node
  is never half-saved.
- **Right-click a node** for `Enable` / `Disable`, plus `Enable All` /
  `Disable All`. A disabled node renders gray with a `Disabled` badge,
  keeps its parameters, and is skipped by the flow, the validation and the
  YAML it generates.
- **A star** on the node means it has been applied and validated at least
  once in this project. Stars persist with the project.
- **Every node dialog has a padlock button** (M128; icon-only since M154)
  on its right-hand action row.  The glyph is the state, not a word: a
  closed padlock means the module is locked, an open one means it is still
  open, and clicking it flips both the state and the drawing.  Locking runs
  the full validation behind a foreground progress
  bar, so a long check never freezes the window; a failed check lists the
  findings in a message box and leaves the node unlocked and editable.
  Locking means *this module's input is finished and still valid*.  The
  `Lock & Next  →` caption is fixed on nodes 01-06: it performs the check,
  the lock and the jump in one click, and never names a particular successor
  because ICT-only / FCT-only / Full choose different routes.  The real
  successor is resolved internally from the plan.
- **Gating follows the padlocks, not the clock**: node 01 unlocks both
  02 and 03; either branch (02 parse or 03 firmware) unlocks 04
  Station Resources; 04 unlocks 05 and 06 together; 05 or 06 unlocks 07.
  An FCT-only project is still legal - the ICT nodes grey out instead of
  blocking the chain, and an ICT-only project greys 03 and 06 the same
  way.
- **Unlocking cascades forward**: releasing a node also releases every
  later node, so a changed upstream fact always re-opens the modules it
  feeds.  The cascade only sticks when the node really changes (M139): an
  `Unlock` you close without editing restores every lock it released.
- **The padlock on node 07 is the only YAML write** (M135): nodes 01-06
  write what you type straight into the model and close with `Exit`, so
  there is no per-node write button to press - the YAML file is written
  once, on node 07, by the padlock.  The padlock validates, writes
  atomically and locks; a failed write keeps the window open with the
  findings.
- **`Next` and `Save Draft` live inside the dialog** (M124 / M127). Node 01
  hands over to 02, 02 and 03 both hand over to 04, and 04 to 05. Node 07
  is the end of the chain and shows no `Next`; `Save Draft` is on every
  node window and writes the current (possibly incomplete) values to the
  draft YAML without validating them.
- **The page carries the flowchart only** (M127): the old `Cancel` /
  `Save Draft` / `Next` footer and the top `Export to Excel` strip are
  gone. The workbook export stays in `File -> Export Config Workbook...`.
- **Cards are colour-coded and badged** (M128): grey = not used by the
  project (the ICT / FCT switch in node 01 skips it), pale yellow = still
  to be configured, green = locked and complete. The bottom-right badge
  reads `Empty`, `Edited` or `Completed` / `Unused` to match. Lock states
  travel with the project - reopening a YAML restores the padlocks.
- **Node 04 Station Resources lays out on one screen** (M188): a sticky
  header with the green match strip and `Check availability` / `Acquire
  configuration from Station`, an `ATE FIXTURE` / `POWER` row, one
  full-width `ICT` card with `Power nets` / `Clocks` / `Rails` tabs, and
  two folded `CONSOLE` / `NETWORKING` bars. Capability is read-only
  (mirrored from the station), assignment is editable, and a red strip
  under the match strip lists any plan-vs-station mismatch.
- **Every node dialog is resizable** (M124): minimize / maximize and
  free resize are enabled, the width you see is a *minimum*, long
  content scrolls both ways instead of being clipped, and form fields
  stop growing at a sensible cap - a wide window no longer stretches a
  four-character field across the whole row.
- **Node 01 shows the file name, not the full path** (M124): SPF / NET /
  BOM / workbook rows display the base name, with the full path in the
  tooltip.
- **File -> Close Yaml empties every node** (M124): the project values
  are replaced by the schema defaults, so opening a node right after a
  close never shows the previous project's data.
- **Close Yaml also clears every lock and badge** (M128): the flowchart
  returns to the untouched state. Loading another YAML clears the old
  values first, then fills every node from that file - including the
  padlock state it carries in `yaml_build.locks`.

### Node window controls

| Control | Behaviour |
|---|---|
| `← Back` | previous step, writes nothing; absent on node 01 |
| `Lock & Next  →` | validate, lock, save the draft, open the next step for the current plan; the caption is constant because ICT-only / FCT-only skip nodes |
| `Save Draft` | writes the project draft YAML now, stays open, no validation |
| `Exit` | closes and discards edits made after the last Save Draft |

If the draft write fails the window stays open and the status line reads `Draft NOT saved: <reason>.`

The window uses the native macOS / Windows title bar for minimize and
maximize; there is no custom in-window Maximize button.

### Resume a saved draft (M187)

`Save Draft` is the only action that survives a restart; `Exit` only
discards edits made after the last `Save Draft`. When a draft for this
project is newer than the last session state, the page shows the inline
`Draft found for this project` strip (not a pop-up) with `Continue draft`,
`Open folder`, `Start new`, and `×`. `Continue draft` loads the draft,
restores its marks / locks / visited and selects the next unlocked node.
`Start new` and `×` leave the draft on disk and ignore it until a newer
draft appears. The strip is 66 px tall and never blocks the page.

## One project at a time (M140)

The Yaml Build nodes always belong to exactly ONE project. Two rules make
that safe:

- **Close Yaml is a full reset.** It drops the module parameters *and*
  every piece of project data the nodes hold: the parsed netlist, the
  channel allocation, the ICT / FCT sequences, the firmware config, the
  equipment config, the marks and the locks. Every node window is rebuilt
  from the empty model, so node 02 cannot show the previous project's nets
  and node 05 cannot keep its steps.
- **The draft on disk is forgotten too.** The nodes keep a restart-safe
  draft in `state/yamlbuild_state.json` under the work directory (the
  package config is never written by this store); Close Yaml removes this
  project's entry (M141), so a relaunch cannot reload the project you
  closed.
- **Loading a YAML replaces the state, it never merges.** A file that
  carries no netlist (an FCT-only project, for example) therefore starts
  with an empty netlist instead of inheriting the last ICT project's.

`01 Design Input` shows the currently loaded project, locked. Unlocking it
keeps the SAME file: edit the definition, re-lock it, adjust limits or test
items in 02-06, and node 07 then decides whether to overwrite the YAML or
save a new file. Every node from 02 to 07 prints the project it edits on its
first line (`Project ... · Core ... · SW ... · HW ... · Batch ...`), so a
window can never be mistaken for another project.

## Node 01 - Design Input

![Design Input panel](images/06_yaml_design_input.png)

Three cards, top to bottom: **Product Information**, then **Design Files
for ICT** and **Pre-Configure for FCT** side by side.

**Product Information** is a two-column grid, so the rows use the width
without stretching a short field across the dialog:

| Row | Left | Right |
|---|---|---|
| 1 | `Product Part #` (editable) | `Core ID` (editable) |
| 2 | `FSW Revision` | `700 HW Revision` |
| 3 | `Batch #` | detail of the customized / deviation batch |

Both revisions are dropdowns: `Rev A` ... `Rev H` plus `Customized ...`.
Picking `Customized ...` asks for the text; cancelling keeps the previous
choice. A value loaded from an older YAML is added as its own item and
stays verbatim (e.g. `1.0.3` or `Rev C-2`), so an old project never gets
silently rewritten.

Each card has its own `Enable` checkbox. Clearing it turns the whole card
grey - labels, radios, buttons, dropdowns and text - not just the
controls, so a disabled card is unmistakable. The `Enable` checkbox
itself stays clickable.

Three route choices inside **Design Files for ICT**, stacked top to
bottom:

| Route | Input | What it does |
|---|---|---|
| **Route A** `SPF + NET + BoM` | Allegro Smart PDF + netlist (+ BOM) | the normal path: node 02 classifies the nets |
| **Route B** `ICT Excel Spreadsheet (Traditional)` | a traditional ICT Excel | imports a prepared per-net test list |
| **Route C** `MTK ICT Excel Sheet` | the four-sheet workbook written by this tool | round trip for stations that review plans in Excel |

Only one route is live at a time: the two you did not pick - radio label
and its body alike - grey out. **Switching route clears every imported
ICT file**, so a Route A project can never carry a Route B workbook into
node 02; the Event Log says so and you import again for the new route.

Route A fields:

- `Import SPF...` - Allegro Smart PDF only. The title block fills
  **Project Part #** and **Core ID**; both stay editable.
- `Import NET...` - **load only**. The netlist is kept in memory and parsed
  by node 02, never by the import.
- `Import BOM...` - optional and non-blocking. The status line reports
  `records / DNP / conflicts / warnings`. The BOM matters: DNP parts make
  their nets untestable (see node 02).
- **Batch #** - a batch containing `Production` marks the plan as
  production (OEE counts it); anything else stays engineering.

**Pre-Configure for FCT** holds `DUT Board Software` and the list of
supported FCT test types, split into `Standard test steps` (Console
serial, Serial file transfer, SSH SFTP, Message dialogs) and
`FCT-specific test steps` (Wi-Fi, Bluetooth). `Select all` and
`Select none` are shortcuts; selecting nothing is a legal configuration.

The board software picks the default tick set: `linux` ticks everything,
`bare_metal` ticks `Console serial` and `Message dialogs`, `slave_daughter`
ticks `Message dialogs` only. A project YAML that already stores a list -
including an empty one - wins over those defaults.

Every edit is written to the model as you type it; node 07 writes the
project YAML.

### Generate Project Folder (M191)

The **Product Information** card ends with `Generate Project Folder` and
a status label to its left. The button stays disabled until all five
identity fields - `Core ID`, `Product Part #`, `FSW Revision`,
`700 HW Revision` and `Batch #` - are non-empty; clearing any one of them
greys it again.

Pressing it creates the project workspace under the project root
(`MTK_GUI\projects` beside the executable in a package, `<repo>/projects`
from source):

```text
projects/<Core ID>_<Product Part#>_<FSW Revision>/
  project.json
  assets/
  runs/
  exports/
```

- The folder name joins the three fields with `_`. Whitespace is removed
  (`Rev A` -> `RevA`), the Windows-forbidden characters (`<>:"/\|?*`)
  become `-`, a blank component falls back to `NA`, repeated dashes
  collapse and an over-long name is capped with a short deterministic
  hash.
- `project.json` records `schema_version`, `created_at`, the five
  identity values and the folder name. It is written once, atomically,
  inside the newly created folder only.
- `assets/` holds the project's scripts and files, `runs/` the per-run
  evidence folders and `exports/` the archived plan copies.  After the
  folder exists, the `Assets` button beside `Enable` in
  `Pre-Configure for FCT` opens it directly.  Before generation the button
  is grey and its tooltip reads `Generate Project Folder first`; opening
  the folder never creates it.
- An existing folder is left untouched: the button reports
  `Project folder already exists - nothing was changed` and writes
  nothing at all.

`Lock & Next` on node 01 triggers the same generation silently, before it
parses the netlist. A failure on that path only writes a `WARNING` to the
Event Log (`Project folder not generated: <reason>`) and never blocks the
lock. A second trigger on an existing folder does nothing.

## Node 02 - Parse nets for ICT

![Parse Nets for ICT](images/07_yaml_parse_nets.png)

The panel shows the parsed netlist as **two tables side by side** (M129):

- **Parsed Nets** (left) - every net the classifier recognised as a test
  category: `Power`, `SE Clock` or `GND`.
- **Other Nets** (right) - everything parked in `Other`, i.e. not testable
  as it stands.

Both tables share the same columns - `Net Name`, `Category`, `Sub-type`,
`Test Point`, `Nominal`, `Limits`, `Confidence` - and each row carries a
category dropdown, so a net can be moved to another bucket without
re-parsing. `Move Up` / `Move Down` keep the rows in the order you want
them consumed.

The summary line under the tables is the audit trail for this file; on
the 96624 reference board it reads:

```text
Power 82 · SE Clock 20 · GND 4 · Other 2124 · skipped 0 rows
```

Those five numbers add up to the netlist (2 230 here: `82 + 20 + 4 + 2124`,
with `skipped` counting rows the parser refused). Every number is recomputed
from the file on each parse, so a colleague's build is comparable straight
away.

Node 02 is review only (M139): locking node 01 already parses the Route A
netlist, so opening 02 shows the result. `Re-parse nets…` re-reads the
netlist and refills both tables - use it only after the NET file changed
outside the tool. Two behaviours worth knowing:

- nets on DNP parts leave the `Power` bucket once a BOM is applied, because
  they are not testable on the fixture - the same netlist gives `Power 82`
  on its own and a lower power count with the BOM;
- the parse result is written into the model as it is produced, so node 05
  seeds from the latest parse the moment it opens.

## Node 03 - Firmware Config

Node 03 configures **how** the FAT and OOBE images are flashed. It
configures only: there is no execution state, no output tail, no Abort
and no timeout here - flashing happens later, inside the FCT run.

Two slots, FAT on top and OOBE below. Each slot has its own `Enable`
checkbox and picks one method:

| Method | Fields | Verdict |
|---|---|---|
| `CLI command` | `Terminal`, `Command`, `Pass keyword` | the run parses the terminal output: the pass keyword found = PASS, the fail keyword found or nothing = FAIL |
| `3rd-party GUI tool` | `Tool path`, `Arguments`, `Prompt` | the tool window opens; the operator answers the Go / Stop prompt, and that answer is the verdict |

- **The pass keyword is the only judge that counts** (M130): the slot
  used to ask for the same text twice, so a typo in one box made the row
  unpassable. There is one `Pass keyword` field now, and one `Fail
  keyword` that is optional.
- **An unchecked slot greys every field of that slot** (M130c) - text
  boxes, dropdowns, radios and the hint lines - so a half-configured slot
  never looks editable. Both slots unchecked is legal; the footer then
  says `no firmware slot enabled - FCT will run without flashing`.
- A disabled slot collapses to `{enabled: false}` in the YAML, so the
  engine skips it instead of flashing defaults.

The FCT run's firmware rows (`ExternalGui.flash`, see node 06) read this
configuration; changing a terminal or a path here changes the run. With
both slots disabled, the sequence has no flashing stage at all (this is
the FRDM-IMX93 example's state).

## Node 04 - Station Resources

Node 04 lays the plan out on one screen (1408 × 876 at the 1440 × 900
reference). Its values come from the station file
(`Station_Equipment_config.yaml`, chapter `07_station_equipment.md`);
the project YAML stores only an import snapshot and the console channel
names.

| Region | What it holds |
|---|---|
| Sticky header | one mono plan/station/config-time line, then the green match strip (`3 instruments answered *IDN?`, fixture type, rail/clock counts) with `Details`, and `Check availability` / `Acquire configuration from Station` |
| `ATE FIXTURE` / `POWER` | the eight fixture signals (read-only) and the power source, PSU limits, fixture relay and first rails |
| `ICT` | one full-width card with `Power nets` / `Clocks` / `Rails` tabs; only the active tab draws, each has an `Open editor` affordance |
| `CONSOLE` / `NETWORKING` | two folded bars that expand in place; folded, they keep their count, state and `Use in this plan` |
| Bottom bar | the plan-parameter summary (DUT power, nets, clocks, rails) and any note |

- **Capability is read-only, assignment is editable** (FV-34): the rack,
  fixture and peripherals are mirrored from the Equipment page; the
  net→channel rows, clock rows, rail rows and power source are plan data
  edited here.
- **The requirements diff is always visible** (FV-63): when the plan uses
  a resource the station cannot provide, a red strip under the match strip
  lists every missing item as `code: message`. Saving is never blocked,
  but the node-04 flow card carries a red `N missing` badge and Test Work
  Flow's Run preflight refuses to start with the same list in a
  `Station Requirements` box.

## Node 05 - Build ICT Test Sequence

This node opens the ICT step editor - one row per test or operation, in the
canonical order the engine runs them:

```text
Power On DUT -> rails capture (Start) -> voltage rows -> clock rows
-> GPIO drive/read/toggle -> rails capture (End) -> Power Off DUT
```

Rails capture brackets the measurement block, so the waveform belongs to one
run. Each row carries its test point, limits, timeout and channel; double
click a row to edit it. The dialog re-seeds itself from an existing sequence,
so loading a saved plan and re-opening node 05 shows the stored rows instead
of an empty table.

The Test Work Flow table is a read-only result view of this sequence:
double clicking an ICT row opens the same editor, so there is exactly one
place to change a step.

## Node 06 - Build FCT Test Sequence

Same editor shape, FCT content: Operation rows (`power_on`, `power_off`,
`reset_instruments`, `delay`), console rows (`Console.serial` / `ssh` /
`cli`), Message dialogs, Transfer rows (`sftp_put` / `sftp_get` /
`serial_put` / `serial_pull`), ExternalGui rows (`flash` / `test`), and RF
rows (`Wifi.scan` / `ping` / `iperf`, `Bluetooth.rssi` / `pair` / `tone`).
The **Add Step** menu lists the seven FCT categories; Measurement (R-GND /
voltage / clock) and the ICT-only operations are offered in node 05, not
here.

Every console row must name what it expects (`Expect pass`, `Expect
fail`); a row without a judge cannot pass, and the save is blocked with
that reason.  A deliberate setup row (for example, waiting for a login
prompt) is marked **Setup only — no verdict (SKIP this row)**; it runs
as SKIP and never claims a PASS.

A new row is created with the minimum routing skeleton for its type
(`fct_console` / `action` / `fct_rf` / `style`), but never with an
invented command, keyword, SSID or threshold.  The operator still
supplies the evidence.  The console **Channel** field is a pick list
fed by the Console panel (`ser1`, `ssh1`, ...); a Console.serial / ssh
row without a channel is refused at save time.  A GUI flash row
(`ExternalGui.flash`) keeps `flash_gui_path` empty in the row: the
runner resolves the **HOST PC ▸ Flash Tool Path** from the Equipment
page at run time.

Steps can also be drafted in the Console window: `Annotate` produces one
combined step, `Record` splits every TX into its own step.  Press
`Import from Console capture` here to append those drafts; they are
ordinary editable rows, not a separate test type.


## Node 07 - Apply & Save

The end of the chain. It shows the generated YAML read-only and the
validation state, then offers two independent outputs in a fixed order:

- **The padlock** - validate and write the project YAML in place. It is
  the only YAML write action.
- **`YAML → MTK Excel`** - write the four-sheet MTK ICT workbook. It
  never writes the YAML.

Node 07 shows no `Next`. If validation fails, the findings are listed and
nothing is written. A run in progress puts the panel read-only with a
notice, so configuration cannot change under a running test.

## Saving, validating, exporting

- **The padlock** on node 07: validate, apply to the model, write the
  project YAML in place (see node 07 above).
- **`Save Draft`** in every node dialog (M127): snapshot the current node
  values - no validation, no file is deleted - and the window reports the
  draft path. An unfinished node can be parked this way and finished later.
- **File -> Save Yaml (current file)** (`Ctrl+S`) writes the current file;
  **File -> Save Yaml As... (current file)** (`Ctrl+Shift+S`) writes a named
  copy; **File -> Close Yaml** clears the page.
- An empty sequence raises `No Test Items - Save anyway?`; answering **No**
  keeps you in the editor.
- **Plan version** in the header is copied into the YAML and bumps with each
  iteration (`Draft` -> `Final`).
- **File -> Excel** holds the review paths: export the config workbook,
  import a traditional ICT plan, import / export the MTK ICT sheet.

Node 07 also exports the MTK ICT Excel Sheet (Info / R-GND / Voltage / Clock). The default file name is MTK_ICT_<CoreID>_<Product#>_<revX>.xlsx in the folder of the chosen YAML target. Limits are filled, DUT result columns and the SN row stay blank.

## Where to go next

- Chapter `15 · Example Build of ICT Test Case` walks the whole page on the
  shipped 96624 plan, with the real numbers for each step.
- Chapter `16 · Example Build of FCT Test Case` does the same for the
  FRDM-IMX93 FCT plan.
