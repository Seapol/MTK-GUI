## 07 · Apply & Save

The end of the chain. This node shows the generated YAML read-only plus a
chosen target file - there is nothing to edit here. The padlock is the only
YAML write action: validate -> atomic write -> reload check -> lock.

### Before you start

- The enabled sequence nodes are locked: node 05 for an ICT plan, node 06
  for an FCT plan, both for a full plan.
- Know the target file the YAML will be written to.
- Resolve any `Review` rows in node 05 and any open findings in node 06
  before returning here.

### Steps

1. Read the `Draft YAML preview (read-only):` box.
2. Check the status line: `Validation: OK`, or `Validation: <n> error(s)`
   with the findings listed underneath.
3. Check `Target file:` - the draft name is derived from the product
   identity. Use `Browse…` to choose where the YAML is written.
4. Lock the node with the padlock. The padlock is the only YAML write
   action: validate -> atomic write -> reload check -> lock.
5. Export the MTK ICT Excel Sheet with `YAML → MTK Excel` when the plan
   has to be reviewed in Excel.

### Example

```text
Target file: C:\MTK\config\A-96624_EVT-Proto-1.yaml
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
reload check -> lock. A failed write leaves the window open and the YAML
untouched.

### The MTK ICT sheet export

`YAML → MTK Excel` writes the four-sheet workbook only; it never writes
the YAML. Export stays disabled while validation reports findings.

### Exit

`Exit` discards edits made since the last Save Draft and writes nothing.

### Check before you lock

- Validation passes; a failed one lists every finding and nothing is
  written.
- The target folder exists and the target file is the one you intend to
  keep.
- A test run in progress makes the panel read-only, so configuration
  cannot change under a running test.

### If the node refuses to lock

- `Validation: <n> error(s)` - the list under it names each finding; fix
  them in the owning node and press again.
- `Apply failed: <reason>` - the file could not be written; the message
  carries the reason.
- `YAML → MTK Excel` is grey - validation is not clean, or the workbook
  export is not allowed for this plan.
