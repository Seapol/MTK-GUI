# FCT Operation

The `Operation` category holds the eight sequence-control steps that
drive the rack, the fixture and the DUT power, rather than judging a DUT
reply. They carry an operation name and optional JSON arguments; they
have no keyword judge.

An operation row ends **DONE** when it completes and **ERROR** when the
platform cannot drive it. It never claims a PASS: a standard operation
is not a product test. Two of the eight steps (`DAQ AI Start` /
`DAQ AI End`) belong to the ICT rails capture and are not offered in
node 06.

## Operation

### init_instruments — Initialise the instruments {#fct-operation-init_instruments}

**What it does**

Initialise the rack instruments at the head of a run so every later
measurement starts from a known state.

**Fields**

The operation name (`Init Instruments`) and optional JSON arguments.

**Pass / Fail / Error**

A completed initialisation is DONE. An instrument that cannot be
reached or initialised is an ERROR on the platform side — no DUT
judgement is made here.

**Failure you will actually see**

The run stops early and the Event Log names the instrument that failed
to initialise.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### reset_instruments — Reset the instruments {#fct-operation-reset_instruments}

**What it does**

Reset the rack instruments at the tail of a run so the bench is left in
a clean state for the next board.

**Fields**

The operation name (`Reset Instruments`) and optional JSON arguments.

**Pass / Fail / Error**

A completed reset is DONE. An instrument that cannot be reset is an
ERROR on the platform side.

**Failure you will actually see**

The teardown row reports the instrument it could not reset and the run
closes with that ERROR.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### fixture_ready — Verify the fixture is ready {#fct-operation-fixture_ready}

**What it does**

Confirm the fixture has clamped the DUT and every in-position signal is
healthy before probing begins.

**Fields**

The operation name (`Fixture Ready`) and optional JSON arguments
(`debounce_ms` defaults to 200: the fixture bits are read twice that far
apart and must agree).

**Pass / Fail / Error**

A ready fixture reports DONE (`FIXTURE READY`). A fixture whose bits do
not settle, a missing fixture signal, or a project logged in as Manual
is an ERROR on the platform side - the row never returns FAIL and never
judges the DUT.

**Failure you will actually see**

`FIXTURE READY` never appears: the row reports `NOT READY - <condition>`,
`Fixture state is not stable - re-seat the board` or
`Fixture Ready needs an ATE fixture - this project logs in as Manual`.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [5. Equipment Page](../05_equipment.md).

### power_on — Power on the DUT {#fct-operation-power_on}

**What it does**

Switch the DUT supply on through the configured power source at the
start of the powered section of the run.

**Fields**

The operation name (`Power On DUT`) and optional JSON arguments. With
adapter power node 06 seeds the generated `MessageGoStop` prompt rows
instead of this row (the prompt text comes from node 04).

**Pass / Fail / Error**

A supply that turns on is DONE. A supply that trips, is not configured
or never comes up is an ERROR on the platform side.

**Failure you will actually see**

The run stops at the power step and the Event Log records the reason
the supply could not be switched.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### power_off — Power off the DUT {#fct-operation-power_off}

**What it does**

Switch the DUT supply off at the end of the powered section of the run.

**Fields**

The operation name (`Power Off DUT`) and optional JSON arguments.

**Pass / Fail / Error**

A supply that turns off cleanly is DONE. A relay or PSU that refuses
the command is an ERROR on the platform side.

**Failure you will actually see**

The teardown row reports the power step that failed to execute.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### daq_ai_start — Start the DAQ capture {#fct-operation-daq_ai_start}

**What it does**

Arm the DAQ analog-input capture so the rail waveform is recorded across
the measurement block. This row belongs to the ICT rails capture; node
06 does not offer it.

**Fields**

The operation name (`DAQ AI Start`) plus `rate_hz` and `arm_lead_ms` in
the argument JSON; the node 05 row editor exposes both.

**Pass / Fail / Error**

An armed capture is DONE. A DAQ channel that will not arm is an ERROR
on the platform side.

**Failure you will actually see**

The rails chart stays empty and the Event Log names the DAQ channel
that would not start.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [5. Equipment Page](../05_equipment.md).

### daq_ai_end — Stop the DAQ capture {#fct-operation-daq_ai_end}

**What it does**

Stop the DAQ capture and commit the recorded rail waveform for the run.
This row belongs to the ICT rails capture; node 06 does not offer it.

**Fields**

The operation name (`DAQ AI End`) plus `window_ms` in the argument JSON;
the node 05 row editor exposes it.

**Pass / Fail / Error**

A clean stop that commits the waveform is DONE. A DAQ channel that will
not stop is an ERROR on the platform side.

**Failure you will actually see**

The rails chart is truncated and the Event Log names the DAQ channel
that would not stop.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [5. Equipment Page](../05_equipment.md).

### delay — Wait a fixed duration {#fct-operation-delay}

**What it does**

Pause the sequence for a fixed time, typically to let a rail settle or a
device finish a handshake.

**Fields**

The duration (`Delay ms`); the timeout field is hidden for this row and
the delay carries no judge.

**Pass / Fail / Error**

A delay always completes as DONE when the platform clock runs; it can
only surface an ERROR if the run is aborted from outside.

**Failure you will actually see**

Nothing is reported for a healthy delay — you only notice it when the
sequence visibly waits longer than you intended.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).
