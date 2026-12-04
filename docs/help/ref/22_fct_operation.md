# FCT Operation

The `Operation` category holds the eight sequence-control steps that
drive the rack, the fixture and the DUT power, rather than judging a DUT
reply. They carry an operation name and optional JSON arguments; they
have no keyword judge.

## Operation

### init_instruments — Initialise the instruments {#fct-operation-init_instruments}

**What it does**

Initialise the rack instruments at the head of a run so every later
measurement starts from a known state.

**Fields**

The operation name (`Init Instruments`) and optional JSON arguments.

**Pass / Fail / Error**

A completed initialisation is a PASS. An instrument that cannot be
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

A completed reset is a PASS. An instrument that cannot be reset is an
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

The operation name (`Fixture Ready`) and optional JSON arguments.

**Pass / Fail / Error**

A ready fixture is a PASS. A fixture that reports the DUT is not
clamped or in position is a FAIL on the DUT / fixture side; a missing
DIO channel is an ERROR on the platform side.

**Failure you will actually see**

The run stops at the fixture check and the row reports the signal that
was not in its good state.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [5. Equipment Page](../05_equipment.md).

### power_on — Power on the DUT {#fct-operation-power_on}

**What it does**

Switch the DUT supply on, through the PSU or the external adapter, at
the start of the powered section of the run.

**Fields**

The operation name (`Power On DUT`), the timeout (0 = wait for the
operator forever) and optional JSON arguments.

**Pass / Fail / Error**

A supply that turns on and holds is a PASS. A supply that trips or never
comes up is an ERROR on the platform side.

**Failure you will actually see**

The Go/Stop gate asks you to power the DUT; if the supply does not come
up, the run stops and the Event Log records the power step that failed.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### power_off — Power off the DUT {#fct-operation-power_off}

**What it does**

Switch the DUT supply off at the end of the powered section of the run.

**Fields**

The operation name (`Power Off DUT`), the timeout (0 = wait for the
operator forever) and optional JSON arguments.

**Pass / Fail / Error**

A supply that turns off cleanly is a PASS. A relay or PSU that refuses
the command is an ERROR on the platform side.

**Failure you will actually see**

The teardown row reports the power step that failed to execute.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### daq_ai_start — Start the DAQ capture {#fct-operation-daq_ai_start}

**What it does**

Arm the DAQ analog-input capture so the rail waveform is recorded across
the measurement block.

**Fields**

The operation name (`DAQ AI Start`), the capture rate and optional JSON
arguments.

**Pass / Fail / Error**

An armed capture is a PASS. A DAQ channel that will not arm is an ERROR
on the platform side.

**Failure you will actually see**

The rails chart stays empty and the Event Log names the DAQ channel
that would not start.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [5. Equipment Page](../05_equipment.md).

### daq_ai_end — Stop the DAQ capture {#fct-operation-daq_ai_end}

**What it does**

Stop the DAQ capture and commit the recorded rail waveform for the run.

**Fields**

The operation name (`DAQ AI End`) and optional JSON arguments.

**Pass / Fail / Error**

A clean stop that commits the waveform is a PASS. A DAQ channel that
will not stop is an ERROR on the platform side.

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

The duration and the timeout (0 = wait forever); the delay carries no
judge.

**Pass / Fail / Error**

A delay always completes as a PASS when the platform clock runs; it can
only surface an ERROR if the run is aborted from outside.

**Failure you will actually see**

Nothing is reported for a healthy delay — you only notice it when the
sequence visibly waits longer than you intended.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).
