# ICT Step Types

The ICT sequence (node 05) mixes three judged **Measurement** kinds with
platform and operator rows. Every row still ends in one verdict, but
only the three measurement kinds judge the DUT. The operator-facing type
labels are `R-GND`, `Power Voltage` and `Clock Hz`.

## Measurement

### r_gnd — Resistance to ground {#ict-measurement-r_gnd}

**What it does**

Measure the resistance of a net to ground in ohms and compare it to the
row's limits.

**Fields**

The test point (net), `Min (ohm)` / `Max (ohm)` in the row editor, the
timeout, and the DAQ 2-wire channel that drives the reading.

**Pass / Fail / Error**

A reading inside the limit is a PASS. A reading outside it is a FAIL —
the board under test is faulty. A missing or unreadable channel is an
ERROR on the platform side. A `Not tested` row reports `Ignore` at run
time.

**Failure you will actually see**

The row reports its measured value against the limits and lands in the
Overall Result as FAIL or ERROR.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### voltage — DC voltage {#ict-measurement-voltage}

**What it does**

Measure a DC voltage in volts and compare it to the row's limits.

**Fields**

The test point (net), `Expected (V)` / `Min (V)` / `Max (V)` in the row
editor, the timeout, and the instrument channel that drives the reading.
A fresh row defaults to ±0.1 % of the nominal.

**Pass / Fail / Error**

A reading inside the limit is a PASS. A reading outside it is a FAIL —
the board under test is faulty. A missing or unreadable channel is an
ERROR on the platform side. A `Not tested` row reports `Ignore` at run
time.

**Failure you will actually see**

The row reports its measured value against the limits and lands in the
Overall Result as FAIL or ERROR.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### clock — Clock frequency {#ict-measurement-clock}

**What it does**

Measure a clock frequency and compare it to the row's limits.

**Fields**

The clock net, `Expected (kHz)` / `ppm` / `Min (kHz)` / `Max (kHz)` as the
current editor labels them (the released YAML stores `unit: kHz`; a legacy
row carrying `unit: Hz` shows `(Hz)` instead), the
timeout, and the instrument resource (the totalizer for slow clocks, the
counter for fast ones). A fresh row defaults to ±50 ppm.

**Pass / Fail / Error**

A frequency inside the limit is a PASS. A frequency outside it is a
FAIL — the board under test is faulty. A missing or unreadable channel
is an ERROR on the platform side. A `Not tested` row reports `Ignore` at
run time.

**Failure you will actually see**

The row reports its measured frequency against the limits and lands in
the Overall Result as FAIL or ERROR.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

## Operation kinds

Operation rows are structure steps: they end DONE and never claim a PASS.

| Type | Row | What it does |
|---|---|---|
| `instruments` | `Init Instruments` | Opens the instruments. Always the first row. |
| `fixture_ready` | `Fixture Ready` | Checks the fixture is ready to test. |
| `power` | `Power On DUT` / `Power Off DUT` | Switches PSU power; exactly one of each in a PSU sequence. |
| `reset` | `Reset Instruments` | Returns the rack to idle. Always the last row. |
| `daq_ai_start` / `daq_ai_end` | Rails capture pair | Starts / stops the U2355A rail capture around the power step. |

## Neutral kinds

`delay`, `message_ok`, `message_yes_no` and `message_go_stop` are
operator / timing rows. Node 05 generates `MessageGoStop:` prompt rows
from the node 04 prompt lines but has no add menu for the other three:
they exist only when a plan carries them in its YAML.
- a completed positive answer is DONE;
- `Yes / No` with **No** is FAIL; the run continues;
- `Go / Stop` with **Stop** is FAIL and stops the run.

## Blocks and order

The table shows six fixed blocks, in this order:

```text
Setup
Unpowered measurement            (R-GND)
Power up
Powered measurement - voltage
Powered measurement - clock
Teardown
```

- `Init Instruments` must be first and `Reset Instruments` last; both,
  plus the power rows, are frame rows and cannot be deleted.
- `R-GND` rows must sit before the power-on; `Power Voltage` / `Clock Hz`
  rows after it.
- Moving is block-local.
- A sequence in which every row is `Not tested` has no executable step;
  the lock is refused.

## Verdicts

| State | Meaning |
|---|---|
| `DONE` | A structure row completed. Never counts as a product test. |
| `PASS` | A judged measurement landed inside its limits. |
| `FAIL` | A judged measurement landed outside its limits, or a required wait timed out. |
| `ERROR` | The platform could not drive the row (missing channel, missing hook, invalid configuration). |

A `Not tested` row is published disabled: the run table shows `Ignore`
and the report counts it as IGNORE. Any FAIL / ERROR makes the plan FAIL.
