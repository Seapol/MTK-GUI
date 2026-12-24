# Yaml Build Page

> **Where this chapter sits:** the `Yaml Build` tab, third workspace page. Its
> page-header **Help** button opens this chapter; each node window has its own
> `?` button that opens that node's page under `steps/`.
> **Read next:** [steps/01 Design Input](steps/01_design_input.md) - the node
> pages carry the field-by-field detail on purpose, so this chapter stays
> about the page itself.

Yaml Build turns a product's design data and the station's resources into one
validated, repeatable test plan. It is **configuration**, not running: it
produces the project YAML that Test Work Flow later loads and executes.

![The seven-node Yaml Build flow](images/04_yaml_build.png)

## The seven nodes

| Node | Owns | Produces | Page |
|---|---|---|---|
| 01 Design Input | product identity, ICT route, FCT scope | the project shell every later node reads | [steps/01](steps/01_design_input.md) |
| 02 Parse nets for ICT | net class, test point, nominal, POWER IN | the classified net tables | [steps/02](steps/02_parse_nets.md) |
| 03 Firmware Config | flash method and parameters | the ordered firmware list | [steps/03](steps/03_firmware_config.md) |
| 04 Station Resources | which station resource carries which net | resource assignment and rail capture plan | [steps/04](steps/04_station_resource.md) |
| 05 Build ICT Test Sequence | ICT rows, limits, timeout, Not test | the executable ICT sequence | [steps/05](steps/05_build_ict_sequence.md) |
| 06 Build FCT Test Sequence | FCT rows and console judges | the executable FCT sequence | [steps/06](steps/06_build_fct_sequence.md) |
| 07 Apply & Save | validation and the YAML write | the release YAML (+ optional ICT workbook) | [steps/07](steps/07_apply_save.md) |

Nodes 02 / 03 are parallel branches after 01; nodes 05 / 06 are parallel after
04. The bar linearises the two pairs, and `group` decides greying: ICT steps
are greyed when the ICT block is off, FCT steps when the FCT block is off.
Node 07 is the release gate, not a seventh lock.

## Walk a project end to end

1. **Node 01** - fill the five product fields, pick one ICT input route,
   import its files, enable the FCT types you need. Lock the node, then
   `Lock & Next →`.
2. **Node 02** - read the classification, confirm test points and nominals,
   declare `POWER IN` (warnings do not block).
3. **Node 03** - add the firmware items (skippable: an empty list means FCT
   runs without flashing).
4. **Node 04** - assign every power and clock net to a station resource in its
   `R-GND` / `Clock` / `Rails` tables, and set the rail capture channels.
   `Refresh from Station` re-reads the saved station file
   (`Station_Equipment_config.yaml`) if the rack changed.
5. **Node 05** - import the nets into the empty table, then adjust limits,
   timeout and `Not test`.
6. **Node 06** - build the FCT rows; console rows need evidence, firmware rows
   take the node 03 items.
7. **Node 07** - check the release state and the `Validation:` line, raise the
   revision if needed, press `Release`. Then `Go to Test Workflow  →` and run.

## Node window controls

Every node opens in its own window with the same footer:

- `← Back` - return to the previous node without locking the current one
  (absent on node 01 and on a skipped branch).
- The padlock button (icon only) - validate this node and lock it; `Lock &
  Next →` then opens the next reachable step. On node 07 the padlock reads
  `Release` and writes the release file instead.
- `?` - open this node's page under `steps/` in the browser.
- `Save Draft` - write the current edits to a draft; it neither locks the node
  nor produces a runnable file. Hidden on node 07. If saving fails, the footer
  reads `Draft NOT saved: <reason>` and the node stays unlocked.
- `Exit` - close the node; edits made since the last `Save Draft` raise the
  discard confirmation (`Discard changes to this node?`).
- The window uses the native title bar, so it can be minimized and maximized
  like any dialog.

## Handle a draft

A fixed-width `Handle Draft` menu button sits immediately to the right of the
page-header `Help` button. It replaces the old draft banner: there is no
automatic scan for another draft file, and loading a Release never shows a
draft alert.

- **No YAML loaded, or a Release YAML loaded** - `Handle Draft` is grey and
  disabled. A Release is a finished plan, not a draft.
- **A Draft YAML loaded** - `Handle Draft` is highlighted and its drop-down
  menu offers four actions:
  - `Continue Draft` - dismiss the alert and move to the first unfinished
    node of the loaded draft.
  - `Discard Draft` - ask for confirmation, then delete the loaded draft YAML
    and its saved build state and reset Yaml Build to Node 01, starting a
    fresh draft.
  - `Open Folder` - open the folder that contains the loaded draft.
  - `Dismiss` - hide the highlight only; the draft stays loaded and the
    `Handle Draft` button remains in the page header for later use.

Draft state lives in `<work_dir>/state/yamlbuild_state.json` (the station
work folder, never the package `config` tree), keyed by the project identity.

## What the page shows besides the nodes

- **Node 07's read-only YAML preview** - the model as it will be written; it
  repaints from the model, so it shows the effect of a change before releasing.
- **Node 07's release controls** - `Release revision:`, `Release file:` with
  `Browse…`, and the `MTK ICT sheet (after release only)` row with its own
  `Browse…` + `YAML → MTK Excel`.
- **The Review findings** - the validation output listed under the preview on
  node 07 (and in the node that has to fix it).
- **The Handle Draft button** - right of the page Help button; enabled and
  highlighted only while a Draft YAML is loaded (see [Handle a draft](#handle-a-draft)).

Channel allocation has no separate card any more: it is edited inside node 04's
resource tables.

## Releasing and the release file

Node 07 confirms nodes 01-06 read-only, derives the plan scope from node 01 and
writes the formal release YAML:

```text
<Part#>_<CoreID>_<Batch#>_HW-<hw>_SW-<sw>_rev-<plan_version>.yaml
```

`EVT (Proto-1)` becomes `EVT-Proto-1` in the file name only - the YAML keeps
the original batch text. Brackets are dropped and underscores / spaces become
dashes because `_` separates the fields. A Draft keeps its
`..._rev_1.0.0_Draft.yaml` name.

The document carries `plan.kind: release`, `plan.locked: true`,
`plan_version`, `core_id`, `part_number`, `created_at`, `built_with`, and the
six release fields `scope`, `batch`, `hw_version`, `sw_version`, `released_at`,
`nodes_locked`; `Draft` never appears in a release file. The revision has a
single field, `plan_version` - nothing is bumped automatically, so overwriting
an existing file must be confirmed with `Yes`; `No` writes nothing and you
raise the revision instead.

Required nodes follow the scope: 01 and 04 always, 02 and 05 for ICT, 03 and 06
for FCT. A locked node already passed its own checks, so node 07 only checks
the locks, the model validation and the release name - it does not re-run the
node checks.

Unlocking an upstream node drops 07 back to `UNRELEASED` and unlocks the nodes
that depend on it. Re-locking the upstream node does **not** re-lock the
downstream ones: each is locked by hand, and that lock is its check.

## Export the MTK ICT workbook

A post-release action on node 07: `YAML → MTK Excel` stays disabled until the
plan is `RELEASED`, and the sheet row is hidden when the plan has no ICT block.
(The `File > Excel > Export MTK ICT Sheet (Route C)…` entry runs the same
writer under its own gate - see [Menus Reference](03_menus.md).)

The workbook is `MTK_ICT_<CoreID>_<Part#>_<revHW>_rev-<plan_version>.xlsx` with
four sheets: `Info`, `R-GND`, `Voltage`, `Clock`.

A net with missing nominal or limits keeps its row with blank cells, and
missing limits mean one-sided or no-criterion checks on import. The workbook
carries a structure fingerprint: sheet names, headers and net rows must match
the release export. Only nominal values and limits may be edited - power nets
are added or removed in Yaml Build and exported again.

## Rules that hold for the whole page

- A runnable YAML is written only by node 07's `Release`. Nodes 01-06 edit the
  model; `Save Draft` never produces a runnable file, and Test Work Flow
  refuses a draft with `This YAML is a Draft`.
- A YAML from an older format is rejected - rebuild it with the current version
  instead of hand-editing it.
- Changing an upstream node unlocks the nodes that depend on it; recheck node
  05 or 06 after such a change.
- Node 04 never stores `Not test`; node 05 does. The runtime `Not test` state in
  Test Work Flow is temporary and never written back.
- ICT values use Ω, V and kHz everywhere - UI, YAML, thresholds, results.
  Clock values are kHz from node 02 through the released YAML.
- Neither ICT nor FCT generates general-purpose I/O test rows.
- An Operator cannot open Yaml Build or change a saved plan.

## If the page will not let you work

| Symptom | Cause | Fix |
|---|---|---|
| Yaml Build tab is missing | you are an Operator account | ask a supervisor to author the plan |
| A node refuses to open | the previous node is not locked | lock the previous node, or use `← Back` to inspect it |
| `Save Draft` refused | the node has a blocking finding | fix the finding shown in the node window |
| `Validation: <n> error(s)` on node 07 | the model has findings | fix them in the named node, then re-lock it |
| `Release` grey | not every required node is valid + locked | read the `UNRELEASED` state line and the upstream list |
| Test Work Flow refuses the file as a Draft | you loaded a draft, not a release | release it on node 07 first |
