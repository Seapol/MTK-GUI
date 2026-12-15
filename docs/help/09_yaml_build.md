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
04. A project that enables only one branch skips the other - the band is drawn
left to right, but the real successor depends on the ICT / FCT switches set on
node 01. Node 07 is the release gate, not a seventh lock.

## Walk a project end to end

1. **Node 01** - fill the five product fields, pick one ICT input route,
   import its files, enable the FCT types you need. `Lock & Next`.
2. **Node 02** - read the classification, confirm test points and nominals,
   declare `POWER IN`. `Lock & Next` (warnings do not block).
3. **Node 03** - add the firmware items (skippable: an empty list means FCT
   runs without flashing). `Lock & Next`.
4. **Node 04** - assign every power and clock net to a station resource and
   the rail capture channels. `Refresh from Station` first if the rack
   changed. `Lock & Next`.
5. **Node 05** - `Import Nets` into the empty table, then adjust limits,
   timeout and `Not test`. `Lock & Next`.
6. **Node 06** - build the FCT rows; console rows need evidence, firmware rows
   take the node 03 items. `Lock & Next`.
7. **Node 07** - check `N / M required nodes valid + locked`, raise the release
   revision if needed, `Release`. Then `Go to Test Workflow` and run.

## Node window controls

Every node opens in its own window with the same footer:

- `← Back` - return to the previous node without locking the current one.
- `Lock & Next →` - validate this node and open the next one.
- `Save Draft` - write the current edits to a draft; it neither locks the node
  nor produces a runnable file.
- `Exit` - close Yaml Build; unsaved edits raise `Draft NOT saved: <reason>`
  and the window stays open.
- No Maximize control - node windows are fixed-size dialogs.

## Resume a draft

When the selected project has an unfinished draft, the page shows the strip
`Draft found for this project` with `Continue draft` and `Start new`. The strip
is 66 px high so it never pushes the node cards out of the window. Draft state
lives in `state/yamlbuild_state.json`, not in `config/`.

## Who does what

| Role | On this page |
|---|---|
| **Supervisor / test engineer** | opens Yaml Build, edits every node, locks each node, resolves Review findings, writes the YAML on node 07 - only a Supervisor account can enter Yaml Build |
| **Operator** | no Yaml Build entry; may edit the Equipment page within granted permissions, runs the saved plan, reads the result |
| **Supervisor at run time** | may change the temporary `Not test` state in Test Work Flow while the run is Idle; that state is never written back to YAML |

## What the page shows besides the nodes

- **The read-only YAML preview** - the model as it will be written, updated as
  nodes lock. Use it to see the effect of a change before releasing.
- **The Channel Allocation card** - the console / SSH channel and rail budget
  the plan will claim, drawn from the station file:

![Channel Allocation card](images/05_channel_allocation.png)
- **The save buttons on node 07** - the only place a release is produced.
- **The Review findings** - validation output listed under the preview on node
  07, each naming the node that has to fix it.

## Releasing and the release file

Node 07 confirms nodes 01-06 read-only, derives the plan scope from node 01 and
writes the formal release YAML:

```text
<Part#>_<CoreID>_<Batch>_HW-<hw>_SW-<sw>_rev-<revision>.yaml
```

`EVT (Proto-1)` becomes `EVT-Proto-1` in the file name only - the YAML keeps
the original batch text. Underscores and spaces become dashes because `_`
separates the fields. A Draft keeps its `..._rev_1.0.0_Draft.yaml` name.

The document carries `plan.kind: release`, `locked: true`, and the six release
fields `scope`, `batch`, `hw_version`, `sw_version`, `released_at`,
`nodes_locked`; `Draft` never appears in a release file. The revision has a
single field, `plan_version` - nothing is bumped automatically, so overwriting
an existing file must be confirmed with `Yes`; `No` writes nothing and you raise
the revision instead.

Required nodes follow the scope: 01 and 04 always, 02 and 05 for ICT, 03 and 06
for FCT. A locked node already passed its own checks, so node 07 only checks
the locks, the model validation and the release name - it does not re-run the
node checks.

Unlocking an upstream node drops 07 back to `UNRELEASED` and unlocks the nodes
that depend on it. Re-locking the upstream node does **not** re-lock the
downstream ones: each is locked by hand, and that lock is its check.

## Export the MTK ICT workbook

A post-release action: it stays disabled until the plan is `RELEASED`, and is
disabled when the plan has no ICT block. The workbook is
`MTK_ICT_<CoreID>_<Product#>_<revHW>_rev-<revision>.xlsx` with four sheets:
`Info`, `R-GND`, `Voltage`, `Clock`.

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
- Neither ICT nor FCT generates general-purpose I/O test rows.
- An Operator cannot open Yaml Build or change a saved plan.

## If the page will not let you work

| Symptom | Cause | Fix |
|---|---|---|
| Yaml Build tab is missing | you are an Operator account | ask a supervisor to author the plan |
| Node refuses to open | the previous node is not locked | lock the previous node, or use `← Back` to inspect it |
| `Save Draft` refused | the node has a blocking finding | fix the finding shown in the node window |
| `Validation: <n> error(s)` on node 07 | the model has findings | fix them in the named node, then re-lock it |
| Release button grey | not every required node is valid + locked | read the `N / M required nodes valid + locked` line |
| Test Work Flow refuses the file as a Draft | you loaded a draft, not a release | release it on node 07 first |
