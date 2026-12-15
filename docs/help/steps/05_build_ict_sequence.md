## 05 · Build ICT Test Sequence

> Node 05 of the seven-node [Yaml Build](../09_yaml_build.md) wizard. Previous: [04 Station Resources](04_station_resource.md). Next: [06 Build FCT Test Sequence](06_build_fct_sequence.md).

This node authors the executable ICT sequence. It starts from the resources
assigned on node 04 and the nominal values supplied by node 02. The table
uses six fixed blocks: `SETUP`, `OHM`, `POWER`, `DCV`, `CLK` and
`TEARDOWN`.
Node 05 is available to a Supervisor account only. An Operator never opens
this page.

![Node 05 panel - the block skeleton a fresh project starts from](images/steps_05_build_ict.png)
A fresh project opens with the skeleton only: `Init Instruments`,
`Fixture Ready`, `Power Off DUT` and `Reset Instruments` around two empty
test slots. `Add test` fills a slot with the next test item.

### Before you start

- Node 04 is locked and has at least one power net.
- Node 02 supplied the nominal values that node 04 passed down. If a
  nominal is blank, node 05 may fill it; the value is not written back to
  node 02 or node 04.
- The ICT sequence table is empty on the first visit. Do not expect old
  rows to appear automatically; `Import Nets` is the explicit step that
  creates them.

### Steps

1. Confirm node 04 has at least one power net, then press `Import Nets`.
   The table fills with the measurement rows and the default control
   template.
2. Check the `Nominal` values. Fill a blank nominal if node 02 did not
   provide one; edit a value only when node 05 should own the final value.
3. Set or adjust the `Limits`. Leave one side blank for a single-sided
   limit, or both sides blank when a successful reading is enough.
4. Add `Delay`, `MessageOK`, `MessageYesNo` or `MessageGoStop` from the
   standard-operation menu where the sequence needs a wait or an operator
   prompt.
5. Move or delete control rows to match the fixture. Leave measurement
   rows in their own block.
6. Press `Lock & Next  →`.

### Import Nets versus Clear Sequence

- `Import Nets` is enabled only when the table is completely empty and
  node 04 has at least one power net. It inserts the measurement rows from
  node 04 and the default control template. It is a one-shot action; after
  a successful import the button stays grey.
- `Clear Sequence` asks for confirmation, clears the whole table and
  re-enables `Import Nets`. It discards manual limits, timeout, `Not test`
  and row order.
- Changing node 04 after an import does not update node 05 automatically.
  Use `Clear Sequence`, then `Import Nets` again when the resource
  assignment changed.

### The table

| Column | Meaning |
|---|---|
| `#` | Row number in execution order |
| `Step` | Control, measurement or standard-operation name |
| `Type` | `R-GND`, `Power Voltage`, `Clock` or a standard operation |
| `Net / TP` | Measurement point; read-only from node 04 |
| `Nominal` | Voltage in V or frequency in kHz; editable on node 05 |
| `Limits` | Min / max; one side may be blank |
| `Instrument` | Channel or resource; read-only from node 04 |
| `Timeout` | Milliseconds; blank means wait indefinitely |
| `Review` | Nominal/limit conflict flag; not a test verdict |
| `Not test` | Skip this row only; saved in YAML |
Measurement rows (`R-GND`, `Power Voltage`, `Clock`) come from node 04 and
cannot be added, deleted or moved to another block. They stay inside
`OHM`, `DCV` or `CLK`.
Control rows (`Init`, `Fixture`, `DAQ`, `Power`, `Reset`) may be deleted
and may be moved between blocks. Their default order is a template, not a
hard rule.
The default template is placed by block: `SETUP` holds `Init Instruments`
and `Fixture Ready`; `POWER` holds the inlet prompt, `DAQ AI Start`,
`Power On DUT`, `DAQ AI End` and the booted prompt; `TEARDOWN` holds
`Power Off DUT` and `Reset Instruments`. The set is adaptive: a PSU supply
still gets `Power On DUT` / `Power Off DUT`, while an adapter supply uses
`MessageGoStop` for the inlet prompt. If a control row is not needed, delete
it; if a different order makes the fixture safer, move it.

### Standard operations

Use the `Add standard operation` menu for one of the four supported
operations:
- `Delay` - wait for a fixed time. Edit the wait in milliseconds.
- `MessageOK` - show an information message with an OK button.
- `MessageYesNo` - ask a Yes / No question.
- `MessageGoStop` - show the operator Go / Stop prompt.
The default template uses `MessageGoStop` for adapter power prompts and
`MessageYesNo` for confirmation prompts; `MessageOK` is added manually
when needed. A standard operation is inserted inside the currently selected
block and stays block-local; it does not move to another block.

### Limits, Nominal and Review

- The `Nominal` column starts from node 02, passes through node 04
  read-only, and may be changed on node 05. The YAML keeps the last value
  written on node 05; it is not written back to node 02 or node 04.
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
- `Review` is only a flag for a conflict between an upstream nominal
  change and a manual limit. Editing Nominal or Limits on node 05 is the
  final confirmation and removes the flag.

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
- The `Not test` field on Test Work Flow is a different, temporary runtime
  state. It is not this YAML field.

### Example

```text
[SETUP]
#  Step                  Type              Net / TP   Nominal    Limits              Instrument          Timeout  Review  Not test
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
The exact instrument spelling comes from node 04. The example shows a
small excerpt; the real table has all power, voltage and clock rows, and the
default template has nine control operations. The `R-GND` row uses a lower
limit only; the voltage and clock rows show a two-sided limit. Row 8 is
marked `Not test` to show that a standard operation can be skipped without
affecting the rows around it.

### Check before you lock

- At least one row is still executable; the sequence is not entirely
  `Not test`.
- Every measurement row belongs to its own block and has not been deleted.
- Control rows are in an order that makes sense for the fixture; the
  default order is only a suggestion.
- Voltage limits are inside the expected range and clock limits are in
  kHz.
- `Review` rows have been inspected and confirmed.

### If the node refuses to lock

- `Import Nets` is grey - the table is not empty, or node 04 has no power
  net. Clear the table or go back to node 04 / node 02.
- `Lock & Next` is blocked with all rows `Not test` - leave at least one
  row executable.
- A measurement row is missing - use `Clear Sequence`, then `Import Nets`
  again; measurement rows cannot be added manually.
- A row is in the wrong block - move only a control row; measurement rows
  stay in `OHM`, `DCV` or `CLK`.
- A `Review` row still looks unresolved - check whether the nominal changed
  upstream after the manual limit was entered; confirm the row or reset
  the limit.
