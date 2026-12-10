## 07 · Apply & Save

The end of the chain. This node shows the generated YAML read-only and a
chosen target file - there is nothing to edit here. The padlock is the only
YAML write action: validate -> atomic write -> reload check -> lock.

![Node 07 concept map](images/07_apply_save_concept.png)

### Before you start

- The enabled sequence nodes are locked: node 05 for an ICT plan, node 06
  for an FCT plan, both for a full plan.
- Know the target file the YAML will be written to.
- Resolve any `Review` rows in node 05 and any open findings in node 06
  before returning here.

### Steps

1. Read the `Draft YAML preview (read-only):` box.
2. Check the status line: `Validation: OK`, or `Validation: <n> error(s)`
   with one finding per line underneath.
3. Check `Target file:` - the draft name is derived from the product
   identity. Use `Browse…` to choose the directory and file name. A name
   without `.yaml` / `.yml` gets `.yaml` appended.
4. Lock the node with the padlock. The padlock is the only YAML write
   action: validate -> atomic write -> reload check -> lock.
5. Export the MTK ICT Excel Sheet with `YAML → MTK Excel` when the plan
   has to be reviewed in Excel. The same export is available from
   `File ▸ Excel`.

### Example

```text
Target file: C:\MTK\config\MTK12345_P001_MP-(Production)_rev_1.0.0_Draft.yaml
Validation: OK
```

If a node still has a finding, the status line reads:

```text
Validation: 2 error(s)
- node 05: row 6 has no executable step
- node 06: step 'Boot prompt' has no expect-pass judge
```

Fix each finding in the node named on the line, then press the padlock
again. A failed validation writes nothing.

### The padlock

The padlock is the only YAML write action: validate -> atomic write ->
reload check -> lock.

- The target folder is created when it does not exist.
- `Browse…` asks before overwriting an existing target. Once a target is
  chosen, the padlock writes it without a second overwrite prompt.
- The write is atomic: the target keeps its previous content or receives
  the complete document, never a half-written file.
- After the write, the file is loaded again with the normal loader. A
  reload mismatch leaves the node unlocked and reports the reason.
- The archive copy under the project `exports` folder is audit evidence.
  A failed archive copy warns on the status line but does not undo or
  unlock the readable target.

If the node refuses to lock, the message names the stage:

- `Not locked - no target file chosen` - `Browse…` was cancelled.
- `Writing <name>: <reason>` - the target could not be written (read-only
  folder, full disk, permission).
- `Loading <name> back: <reason>` - the file was written but did not load
  back as the same plan.

### The MTK ICT sheet export

`YAML → MTK Excel` writes the four-sheet workbook only; it never writes
the YAML. The path is shown under `MTK ICT sheet`; `Browse…` chooses a
different `.xlsx` path, and the button writes the workbook and reports
the Route C re-import result.

The button is disabled while the padlock validation reports findings:
the tooltip reads `Fix the validation findings before exporting`. It is
also disabled when the plan has `ict_block_enabled = false`; the tooltip
reads `no ICT block in this plan`.

### Check before you lock

- Validation passes; a failed one lists every finding and nothing is
  written.
- The target file is the one you intend to keep; its folder is created
  when missing.
- A test run in progress makes the panel read-only, so configuration
  cannot change under a running test.

### If the node refuses to lock

- `Validation: <n> error(s)` - the list under it names each finding; fix
  them in the owning node and press again.
- `Writing <name>: <reason>` - the file could not be written; the reason
  names the folder or file problem.
- `Loading <name> back: <reason>` - the written file did not round-trip;
  fix the named mismatch before retrying.
- `YAML → MTK Excel` is grey - validation is not clean, or the plan has no
  ICT block.

### Close

`Close` writes nothing. The preview and paths are read-only, so there are
no edits to discard.
