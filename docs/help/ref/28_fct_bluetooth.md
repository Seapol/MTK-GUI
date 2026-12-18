# FCT Bluetooth

The `Bluetooth` category runs radio checks through the DUT's Bluetooth
interface. Bluetooth is direct only: the host Bluetooth adapter talks to
the DUT with no router or access point in the path.

## Bluetooth

### rssi — Bluetooth RSSI {#fct-bluetooth-rssi}

**What it does**

Measure the received signal strength of the DUT's Bluetooth link from
the host adapter.

**Fields**

The RF configuration JSON (mode, expected name / address, RSSI floor)
and the row timeout.

**Pass / Fail / Error**

An RSSI at or above the expected level is a PASS. A level below it, or
a DUT that cannot be seen, is a FAIL. A host Bluetooth adapter that is
missing is an ERROR on the platform side.

**Failure you will actually see**

The row reports the measured level against the expectation, or the
missing-adapter error.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [16. Example Build of FCT Test Case](../16_example_fct.md).

### pair — Bluetooth pair {#fct-bluetooth-pair}

**What it does**

Connect the DUT's Bluetooth controller to the host adapter and verify
the link.

**Fields**

The RF configuration JSON (expected name / address) and the row
timeout.

**Pass / Fail / Error**

A completed pairing is a PASS. A pairing that fails on the DUT side is
a FAIL. A host Bluetooth adapter that is missing is an ERROR on the
platform side.

**Failure you will actually see**

The row reports the pairing failure, or the missing-adapter error.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [16. Example Build of FCT Test Case](../16_example_fct.md).

### tone — Bluetooth audio tone {#fct-bluetooth-tone}

**What it does**

Drive a Bluetooth audio tone through the DUT and judge the audio path.

**Fields**

The RF configuration JSON (mode, expected name / address, RSSI floor)
and the row timeout.

**Pass / Fail / Error**

The row connects the DUT, switches the host audio path and plays the
configured tone segment. A playback that the host actually performed is
a PASS; a tone command that fails, or a DUT that never connected, is a
FAIL. MTK does not listen to the tone: a "heard it" answer belongs to a
separate `Message Yes / No (Console)` row. A host Bluetooth adapter
that is missing is an ERROR on the platform side.

**Failure you will actually see**

The row reports the connection failure or the failed tone playback, or
the missing-adapter error.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [16. Example Build of FCT Test Case](../16_example_fct.md).
