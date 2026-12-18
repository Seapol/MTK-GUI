## 07 · Apply & Save

> Node 07 of the seven-node [Yaml Build](../09_yaml_build.md) wizard. Previous: [06 Build FCT Test Sequence](06_build_fct_sequence.md).

The release gate of the whole Yaml Build. Nodes 01-06 are confirmed here,
never edited: the panel lists every node with its state, derives the plan
scope from node 01, and writes the formal **release** YAML. A release is
the only YAML Test Work Flow will run; a Draft can be loaded and edited,
but it is never runnable.

![Node 07 release gate](images/07_apply_save_concept.png)

### What the node shows

- **Plan scope** - `Full · ICT + FCT`, `ICT only` or `FCT only`, read from
  node 01. It cannot be switched here.
- **Upstream validation** - one row per node:
  `VALID · LOCKED`, `NOT LOCKED`, or `SKIPPED` (greyed out, outside the
  scope). Under the list: `N / M required nodes valid + locked`.
- **Release YAML preview** - the exact document the Release button writes.
- **Release revision**, the **release file** path and the
  **MTK ICT sheet** path.
- **State** - `EMPTY`, `UNRELEASED` or `RELEASED`.

![Node 07 panel - release preview, revision, file paths and state](images/steps_07_apply_save.png)
Node 07 is not a seventh lock. It never appears in the YAML lock set, and
unlocking an upstream node does not lock or unlock 07 itself.

### Before you start

- Every required node is locked. Required means: 01 and 04 always; 02 and
  05 for an ICT plan; 03 and 06 for an FCT plan.
- The scope in node 01 is the plan you intend to release.
- The release revision is the version you want in the file name.
Locking a node already ran that node's own checks, so 07 does not repeat
them. It only checks that the locks exist, that the model validates, that
no required module is disabled and that the release name can be composed.

### Steps

1. Open node 07 and read the upstream list. A `NOT LOCKED` row names the
   node to finish; `SKIPPED` rows are outside this plan's scope.
2. Fix anything the list reports in its own node, then return here.
3. Check the scope line and the release preview.
4. Set the **Release revision** (`x.y.z`). It is the only version field:
   it goes into the file name and into `plan.plan_version`. A value that
   is not three dot-separated numbers is ignored and the field reverts.
5. Check the **Release file** path. The default is the project folder plus
   the canonical name; `Browse…` chooses another folder or name.
6. Press **Release** at the bottom of the node window. The button is
   disabled while the panel is `EMPTY`. The file is written atomically,
   archived, and loaded back. The state turns `RELEASED · rev-x.y.z`,
   `Go to Test Workflow` appears and the button becomes `Re-release`.
7. Export the MTK ICT sheet, if the plan needs Excel review, with
   `YAML → MTK Excel`. This is only possible after the release.
8. Press **Go to Test Workflow** to load the release and open the run page.

### Release file name

```text
<Part#>_<CoreID>_<Batch>_HW-<hw>_SW-<sw>_rev-<revision>.yaml
```
Example:

```text
MTK12345_96317_MP-Production_HW-A_SW-1.2.3_rev-1.0.0.yaml
```
- Brackets are dropped from the **file name only**: the batch
  `EVT (Proto-1)` becomes `EVT-Proto-1`. The YAML keeps the original text.
- Underscores and spaces become dashes, because `_` separates the fields.
- A Draft keeps its old name (`..._rev_1.0.0_Draft.yaml`); only the release
  carries `HW-` / `SW-` and drops `Draft`.

### The release document

`plan.kind` is `release` (never `final`, never `draft`). The header also
carries `scope`, `batch`, `hw_version`, `sw_version`, `released_at` and
`nodes_locked`, plus `locked: true`. The word `Draft` does not appear
anywhere in a release file.
Test Work Flow decides whether a YAML may run from `plan.kind` inside the
file, not from its name - a renamed Draft stays a Draft. A file with
`kind: release` but `locked: false` is treated as damaged and refused.

### Same file name

If the release file already exists, a dialog asks whether to overwrite
that revision. `No` writes nothing: raise the **Release revision** for a
new version. Nothing is bumped automatically.

### State transitions

| State | Meaning |
| --- | --- |
| `EMPTY` | No required node has any content yet. |
| `UNRELEASED` | Content exists, but a required node is unlocked, the model does not validate, a Draft is loaded, or the revision changed after the release. |
| `RELEASED` | Every required node is locked, the model validates, and this revision was written or loaded. |
Unlocking any upstream node drops the state back to `UNRELEASED` at once.
Re-locking does **not** re-lock the downstream nodes: each one is locked
again by hand, and that lock is its check. If a node cannot pass its own
check any more, rebuild from node 01.

### The MTK ICT sheet export

`YAML → MTK Excel` writes the four-sheet workbook (`Info`, `R-GND`,
`Voltage`, `Clock`) and never writes the YAML. It is a post-release
action:
- The export is disabled until the plan is `RELEASED`. The tooltip reads
  `Release the plan in 07 before exporting the sheet`.
- A plan without an ICT block cannot export (`no ICT block in this plan`).
- The default name carries the release revision:
  `MTK_ICT_<CoreID>_<Part#>_<revHW>_rev-<revision>.xlsx`.
- A net without nominal / limits keeps its row with blank cells; missing
  limits are treated as one-sided or no-criterion rows on import.
- The workbook carries a structure fingerprint. Names, headers and net
  rows must match the release export; only nominal values and limits may
  be edited. Adding, removing or reordering a power net is refused -
  change it in Yaml Build and export again.

### Example

A plan with all six required nodes locked, revision `1.0.0`:
1. Open 07. The left list shows six rows `VALID · LOCKED`; the status bar
   reads `UNRELEASED`.
2. `Release` -> the file `MTK12345_96317_MP-Production_HW-A_SW-1.2.3_rev-1.0.0.yaml`
   is written, read back, compared with the open plan, and only then the
   bar turns `RELEASED · rev-1.0.0`.
3. `YAML -> MTK Excel` -> `MTK_ICT_96317_MTK12345_revA_rev-1.0.0.xlsx`
   lands beside it with the four sheets.
4. `Go to Test Workflow` -> the run page opens with this release loaded.
Change anything upstream afterwards and step 2 must be repeated: the
status bar drops to `UNRELEASED` as soon as one required node is open.

### If the node refuses to release

- `... is not locked - open it, check it and lock it there` - an upstream
  node is still open.
- `Validation: <n> error(s)` - the findings are listed under the preview;
  fix them in the named node.
- `Writing <name>: <reason>` - the folder or file could not be written; the
  target keeps its previous content.
- `Loading <name> back: <reason>` - the file did not read back as the same
  plan; nothing is marked released.
- `already exists - raise the release revision first` - the overwrite
  question was answered with `No`.

### Exit

`Exit` writes nothing. Node 07 has no `Save Draft`: the footer carries
`← Back`, the release button (`Release` / `Re-release`) and the help
icon. The only editable fields are the release revision and the two
output paths.
