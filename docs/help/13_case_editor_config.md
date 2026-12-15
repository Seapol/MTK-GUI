# Case Editor & Configuration

> **Where this chapter sits:** the three "edit the plan by hand" pages -
> `cases` (case editor), `case_io` (review-Excel round trip) and `config`
> (schema-driven config editor). The `Help` button in each action bar opens this
> chapter.
> **Read next:** [Yaml Build](09_yaml_build.md) for the guided path that writes
> the same YAML, [Audit & Security](12_audit_security.md) for who may edit.

All three pages read and write the **same project YAML** through a store, take a
snapshot before every write and append to an audit trail. None of them is read by
the engine while a run is in progress: a save applies to the next load.

## CaseEditorPage (route `cases`)

![CaseEditorPage - test cases grouped by network with the edit form](images/13_case_editor.png)

The layout is a top action bar, a horizontal splitter and a read-only
traceability panel at the bottom (110 px).

**Top bar, left to right:** one checkbox per dimension - `R-GND tests`,
`Voltage tests`, `Power-up timing tests` - then the YAML path, then
`Lock case` (becomes `Unlock case` for a locked case), `Save changes (snapshot +
audit)` and `Help`.

**Left pane:** the case tree with the headers `Case`, `Priority`, `Dimension`,
`State`. `Dimension` shows `R-GND` / `Voltage` / `Power-up timing`; `State` shows
the case `State` value or `🔒已锁定` for a version-locked case.

**Right pane:** the detail form plus the `Upstream/Downstream topology` group.

| Field | Editable | Notes |
|---|---|---|
| `Case name` | no | identity, set by the generator or by an import |
| `Type` | no | the case kind (`r_gnd`, `voltage`, `clock`, ...) |
| `Enable` | yes | the row-level enable flag |
| `Wait (ms)` | yes | `wait_ms` |
| `Timeout (ms)` | yes | `timeout_ms`; empty means wait indefinitely |
| `Retries` | yes | integer, default 0 |
| `Skip condition` | yes | `skip_if` expression, free text |
| `Unit` | no | Ω / V / kHz, taken from the case kind |
| `Limit min` / `Limit max` | yes | one-sided is legal; both empty means a successful reading is PASS |
| `Priority (power-tree level)` | yes | ordering inside the power tree |
| `Power domain` | yes | which rail the case belongs to |
| `Instrument` | yes | `DAQM` / `DAQ` / `DMM` / `SCOPE` / `—` |
| `Notes` | yes | free text, kept in the YAML |

### Edit one case, step by step

1. Open `cases`. The tree lists every `ict_test_cases` entry grouped by
   dimension.
2. Click a case - the form fills, and the topology group shows its `Upstream:`
   and `Downstream:` links in power-tree order.
3. Change the fields you need. `Case name`, `Type` and `Unit` stay read-only.
4. Press `Save changes (snapshot + audit)`. The store snapshots the YAML, writes
   the change and appends one history entry; the tree re-renders and re-selects
   the case you edited.
5. Read the traceability panel at the bottom - it is the read-only history of
   every save, lock and import applied through this page.

If no case is selected the page answers `No case selected` and writes nothing.

### Lock and unlock

- `Lock case` freezes the selected case; the button then reads `Unlock case`.
- A locked case refuses edits: the page shows a `Locked` dialog with
  `Case is version-locked; editing is not allowed` and the trace line
  `Save blocked: <name> is locked`. Nothing is written.
- A locked case is also skipped by the dimension checkboxes - a group toggle
  never changes a locked case, so freezing one case does not fight the group
  switch.
- Unlock, edit, then lock again: that is the review-freeze cycle.

### Dimension checkboxes

Toggling `R-GND tests` (or `Voltage tests`, `Power-up timing tests`) enables or
disables **every unlocked case in that dimension** in one write. The
traceability panel reports `<dimension> tests enabled|disabled (<n> case
updates)`. A checkbox shows checked only when the dimension has cases and all of
them are enabled.

## Case I/O (route `case_io`)

Two rows, then a summary line and a scrollable log:

- `Export:` + `Export review Excel (17-col)` - writes the current cases to a
  17-column review workbook. A blank path means
  `<yaml folder>/review/ICT_REVIEW_<yyyyMMdd-HHmmss>.xlsx`. With no
  `ict_test_cases` in the project the export is refused:
  `Export blocked: no ict_test_cases in this project`.
- `Import:` + `Import revised Excel` - imports the engineer-edited workbook
  through snapshot → pre-flight diff → apply → audit history.

The import guards, and what the log says:

| Situation | Log line | YAML |
|---|---|---|
| empty path | `Import blocked: enter the revised Excel path` | untouched |
| file missing | `Import blocked: file not found <path>` | untouched |
| empty sheet / dirty data | `Import blocked (dirty data / empty sheet): <reason>` | untouched |
| corrupt workbook | `Import blocked (corrupt file): <reason>` | untouched |
| touches a locked case | `Import blocked (lock conflict): [<names>]` | untouched |

A successful import prints `Import diff detail:` followed by added / removed
cases, per-field changes (old → new), instrument re-assignments and ignored
columns, and the new snapshot note.

### Round-trip a case set

1. Press `Export review Excel (17-col)`; note the generated path in the log.
2. Send the workbook to the case owner; they edit values in place, not the
   structure.
3. Paste the returned path into `Import:` and press `Import revised Excel`.
4. Read the diff block before trusting the result - it names every changed
   field.
5. Check the traceability log for the import entry and its snapshot note.

## ConfigPage (route `config`)

![ConfigPage - schema-driven sections with inline validation](images/13_config_page.png)

A schema-driven visual YAML editor: sections come from `config_spec.SECTIONS`,
each field renders its label, an editor matching its type and an inline error
label. Types drive the widget - checkbox for bool, combo for choice, line edit
for string / number / path, a one-item-per-line box for string lists, password
edit for secrets.

**Top bar:** the YAML path, `Validate all`, `Diff`, the snapshot combo,
`Rollback`, then `Save (format + snapshot)` and `Help`. The summary line under
the bar carries the verdict of the last action.

| Section | Fields |
|---|---|
| `project` | `Software version`, `Config revision`*, `Product part number`, `Core ID`, `Batch number`*, `Stop on failure`, `Stop on short`, `Retries`, `Global timeout (s)`, `Schedule mode`, `Max parallel` |
| `firmware` | `FAT image path`, `OOBE image path`, `Flash connect timeout (s)`, `Write timeout (s)`, `Verify timeout (s)`, `Verify after flash`, `Version rule` |
| `equipment` | `Host OS`, `Test software`, `Comm timeout (s)`, `Device alias`, `Channel config` |
| `sharepoint` | `Enable cloud archive`, `Project URL`, `Corporate account`, `Corporate password`, `Token`, `Upload retries`, `Resume on disconnect`, `Overwrite policy`, `Cloud archive dir`, `Archive whitelist` |

`*` = required. A path field with `exists=True` must point at an existing file.

- `Validate all` validates every field and writes either
  `Validation failed: <n> issue(s):` with one line per issue
  (`<dotted path>: <value> - <reason>`) or `Validation passed ✔`.
- `Diff` lists the pending differences against the saved YAML.
- `Save (format + snapshot)` validates first. On failure the summary reads
  `Validation failed; save blocked` and a modal `Validation failed` dialog lists
  the issues; nothing is written. On success it snapshots, writes the formatted
  YAML and reports `Saved <n> change(s), ...`.
- `Rollback` restores the snapshot selected in the combo and reports
  `Rolled back to <snap_id> ...`; the restore is written immediately.

### Change a setting safely

1. Open `config`; the form loads the current YAML.
2. Edit a field - the inline error label under it clears as the value becomes
   valid.
3. Press `Validate all` for the full picture, then `Diff` to see exactly what
   will change.
4. Press `Save (format + snapshot)`.
5. If a later step misbehaves, pick the previous entry in the snapshot combo and
   press `Rollback`.

Unknown keys outside the registered sections are preserved on save but are not
editable here - edit the file directly and reload if you must change them.

## Troubleshooting these three pages

| Symptom | Cause | Fix |
|---|---|---|
| `Save blocked: <name> is locked` | the case is version-locked | press `Unlock case`, edit, lock again |
| `No case selected` | nothing is selected in the tree | click the case row first |
| a dimension toggle changed many cases | the toggle writes the whole group of unlocked cases | re-toggle, then set individual cases with the form |
| `Validation failed; save blocked` | at least one field failed schema validation | `Validate all`, fix every listed field, save again |
| rollback combo is empty | no snapshot exists yet | make one successful save first |
| `Import blocked (lock conflict)` | the workbook would overwrite a locked case | unlock those cases or remove them from the workbook |
| instrument combo shows a different device than the YAML | the stored value is not in the choice list, so the combo falls back | set the instrument explicitly and save |

## Related chapters

- [Yaml Build](09_yaml_build.md) - the guided path that writes the same project
  YAML, and the release gate that decides when it may be run.
- [Reports & Logs](11_reports_logs.md) - where the results of these cases end up.
- [Audit & Security](12_audit_security.md) - who may edit cases or config.
