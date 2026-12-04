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

The RF configuration, the timeout and the retries.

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

Pair, trust and connect the DUT's Bluetooth controller to the host
adapter.

**Fields**

The RF configuration (for example the host address), the timeout and
the retries.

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

The RF configuration, the timeout and the retries.

**Pass / Fail / Error**

A tone that comes through is a PASS. A tone that does not is a FAIL —
the DUT's audio path is faulty. A host Bluetooth adapter that is missing
is an ERROR on the platform side.

**Failure you will actually see**

The row reports the audio failure, or the missing-adapter error.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [16. Example Build of FCT Test Case](../16_example_fct.md).
