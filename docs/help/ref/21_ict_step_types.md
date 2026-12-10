# ICT Step Types

The ICT sequence (node 05) is one category — `Measurement` — with three
numeric sub-types. Each row is a value read off the instrument channel,
compared against a lower and upper limit, and judged PASS when it lands
inside the range.

## Measurement

### r_gnd — Resistance to ground {#ict-measurement-r_gnd}

**What it does**

Measure the resistance of a net to ground in ohms and compare it to the
row's limits.

**Fields**

The test point (net), a lower and upper limit in Ω, the timeout, and the
instrument channel that drives the reading.

**Pass / Fail / Error**

A reading inside the limit is a PASS. A reading outside it is a FAIL —
the board under test is faulty. A missing or unreadable channel is an
ERROR on the platform side.

**Failure you will actually see**

The row reports its measured value against the limits and lands in the
Overall Result as FAIL or ERROR.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### voltage — DC voltage {#ict-measurement-voltage}

**What it does**

Measure a DC voltage in volts and compare it to the row's limits.

**Fields**

The test point (net), a lower and upper limit in V, the timeout, and the
instrument channel that drives the reading.

**Pass / Fail / Error**

A reading inside the limit is a PASS. A reading outside it is a FAIL —
the board under test is faulty. A missing or unreadable channel is an
ERROR on the platform side.

**Failure you will actually see**

The row reports its measured value against the limits and lands in the
Overall Result as FAIL or ERROR.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### clock — Clock frequency {#ict-measurement-clock}

**What it does**

Measure a clock frequency in kilohertz and compare it to the row's limits.

**Fields**

The clock net, a lower and upper limit in kHz, the timeout, and the
instrument resource (the totalizer for slow clocks, the counter for fast
ones).

**Pass / Fail / Error**

A frequency inside the limit is a PASS. A frequency outside it is a
FAIL — the board under test is faulty. A missing or unreadable channel
is an ERROR on the platform side.

**Failure you will actually see**

The row reports its measured frequency against the limits and lands in
the Overall Result as FAIL or ERROR.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).
