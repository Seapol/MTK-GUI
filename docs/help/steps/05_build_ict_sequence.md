## 05 · Build ICT Test Sequence

> Node 05 of the seven-node [Yaml Build](../09_yaml_build.md) wizard. Previous: [04 Station Resources](04_station_resource.md). Next: [06 Build FCT Test Sequence](06_build_fct_sequence.md).

This node authors the executable ICT sequence. It is generated from the
resources assigned on node 04 and the nominal values supplied by node 02.
The table uses six fixed blocks: `Setup`, `Unpowered measurement`, `Power up`,
`Powered measurement - voltage`, `Powered measurement - clock` and
`Teardown`. Node 05 is available to a Supervisor account only; an Operator
never opens this page.

![Node 05 panel - the skeleton a fresh project starts from](images/steps_05_build_ict.png)

A fresh project opens with the generated skeleton: `Init Instruments`,
`Fixture Ready`, one power-on, `Power Off DUT` and `Reset Instruments`. The
measurement blocks stay empty until node 04 has power / clock rows to seed.

### Before you start

- Node 04 is locked and has at least one power net.
- The sequence seeds itself when the node opens; there is no `Import Nets`
  button and no empty-table state to fill by hand.
- A blank nominal on a measurement row means node 02 did not supply one;
  node 05 may fill it, but the value is never written back to node 02 or 04.

### Steps

1. Review the generated rows; the order follows node 04's power tree.
2. Double-click a row to edit its per-type fields:
   - `R-GND`: `Min (ohm)` / `Max (ohm)`;
   - `Power Voltage`: `Expected (V)` / `Min (V)` / `Max (V)`;
   - `Clock Hz`: `Expected (kHz)` / `ppm` / `Min (kHz)` / `Max (kHz)` as
     the current editor labels them for a kHz row (the released YAML uses
     `unit: kHz`); a legacy row carrying `unit: Hz` shows `(Hz)` instead;
   - `DAQ AI Start` / `DAQ AI End`: `rate_hz` / `arm_lead_ms` and
     `window_ms`.
3. Edit `Timeout` inline; leave it blank to wait indefinitely.
4. Tick `Not tested` inline to skip a single row without deleting it.
5. Use `Add test` for an extra R-GND slot, `Delete step`, `Move Up` /
   `Move Down` (same block only) and `Reset to generated order` when the
   node-04 assignment changed.
6. Press `Lock & Next →`.

### The table

| Column | Meaning |
|---|---|
| `#` | Row number in execution order |
| `Step` | Generated step name, or `R-GND - New net` after `Add test` |
| `Type` | `instruments`, `fixture_ready`, `R-GND`, `Power Voltage`, `Clock Hz`, `daq_ai_start`, `power`, `daq_ai_end`, `reset` |
| `Net / TP` | Measurement point, generated from node 04 |
| `Limits` | Read-only reference; the editable values are in the row editor |
| `Instrument` | Channel / resource, generated from node 04 |
| `Timeout` | Milliseconds, editable inline; blank = wait indefinitely |
| `Not tested` | Skip this row only; saved in the YAML |

There is no `Nominal` column and no `Review` flag on the current table. The
nominal is edited in the per-type row editor (`Expected`), and the last value
written on node 05 is what the YAML keeps.

### Row rules

- `Init Instruments` must be first and `Reset Instruments` last; both, plus
  the `Power On/Off DUT` rows, are frame rows and cannot be deleted.
- Exactly one power-on and one power-off are allowed in a PSU sequence;
  adapter power uses the `MessageGoStop` prompt rows instead.
- `R-GND` rows must sit before the power-on; `Power Voltage` / `Clock Hz`
  rows after it.
- The rails capture pair (`DAQ AI Start` … `DAQ AI End`) may contain only
  the power step (and the adapter prompt rows).
- Moving is block-local: a measurement row stays inside its measurement
  block, and a control row cannot jump across a block boundary.
- `Not tested` is a YAML field. If every row is skipped the sequence has no
  executable step and the lock is refused.

`Delete step` removes any row except the frame rows. Deleting a measurement
row is allowed; use `Reset to generated order` to bring the node-04 rows
back (this discards limits, timeouts, skips and order).

### Prompt rows

`MessageGoStop: ...` rows are generated from the prompt lines on node 04,
for adapter power and confirmation prompts. The panel has **no** add menu for
`Delay`, `MessageOK` or `MessageYesNo`; those step types only exist when a
plan carries them in its YAML. They can be deleted or moved like other
control rows, not created here.

### Limits and defaults

- `R-GND` limits default to `V_PSU / I_limit` when node 04 has both values;
  with no usable PSU data the default is 30.000 Ω.
- Voltage limits default to ±0.1 % of the nominal; clock limits default to
  ±50 ppm. A manual limit is kept as entered - there is no `Review` flag.
- A row may have a lower limit only, an upper limit only, or neither. With
  neither side set, a successful reading is PASS.
- Clock values are stored in **kHz** by the builder (`_ENGINE_UNITS`) and
  edited in kHz with three decimals. A legacy row that still stores
  `unit: Hz` keeps its numbers and shows `(Hz)` in the editor; rebuild a
  plan to get kHz.

### Example

```text
[Setup]
#  Step                  Type            Net / TP                Timeout  Not tested
1  Init Instruments      instruments                             5000
2  Fixture Ready         fixture_ready                           5000

[Unpowered measurement]
3  R-GND - 12V_DECT_1    R-GND           12V_DECT_1 / C1201.1    5000      [ ]

[Power up]
15 DAQ AI Start          daq_ai_start                            5000
16 Power On DUT          power                                   5000
17 DAQ AI End            daq_ai_end                              5000

[Powered measurement - voltage]
18 Power Voltage - 12V_DECT_1  Power Voltage  12V_DECT_1 / C1201.1  5000  [ ]

[Powered measurement - clock]
30 Clock Hz - EXTAL      Clock Hz        EXTAL / R909.1          5000      [ ]

[Teardown]
33 Power Off DUT         power                                   5000
34 Reset Instruments     reset                                   5000
```

This is an excerpt of the shipped 96624 plan (34 rows: 27 measurements,
7 operations). The `Limits` and `Instrument` columns are blank in the table
because they are references; double-click a row to see its stored limits.

### Check before you lock

- At least one row is executable; the sequence is not entirely `Not tested`.
- `Init Instruments` is first and `Reset Instruments` last.
- There is exactly one power-on and one power-off (PSU), and the R-GND rows
  sit before the power-on.
- The rails pair wraps only the power step and the prompts sit inside it.
- Every measurement row still belongs to its own block.

### If the node refuses to lock

- `no test rows left - nothing to run` - every measurement row is `Not
  tested` or deleted; leave one executable.
- `the sequence must start with Init Instruments ...` / `... must end with
  Reset Instruments ...` - the frame rows were moved or deleted.
- `one power-on per sequence ...` / `one power-off per sequence ...` - keep
  exactly one of each for a PSU plan.
- `<name> runs on the wrong side of the power step` - move the R-GND before
  the power-on, or the voltage / clock row after it.
- `Only one rails capture per run` / `DAQ AI capture is not closed ...` -
  keep one `DAQ AI Start` / `DAQ AI End` pair around the power row.
- `Timeout must be a positive number of milliseconds, or empty` - clear the
  bad cell or enter a positive integer.
- `<name> does not belong in the <block> block` - reorder within the block,
  or use `Reset to generated order`.
