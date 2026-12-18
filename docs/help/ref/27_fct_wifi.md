# FCT Wifi

The `Wifi` category runs radio checks through the DUT's Wi-Fi interface.
The route is a plan decision: `router` (DUT station ↔ router AP ↔ host
on wired Ethernet) or `host_hotspot` (the host wireless adapter running
as an AP). A plan states the route explicitly; it is only portable to a
station that declares that capability.

## Wifi

### scan — Wi-Fi scan / RSSI {#fct-wifi-scan}

**What it does**

Ask the DUT to scan its Wi-Fi environment and report the access points
and their signal strength.

**Fields**

The RF configuration JSON (mode, targets, expected SSID / RSSI floor)
and the row timeout.

**Pass / Fail / Error**

A scan that returns the expected network is a PASS. A scan that finds
nothing (or not the expected network) is a FAIL — the DUT's radio is
faulty. A host adapter or route that cannot be brought up is an ERROR
on the platform side.

**Failure you will actually see**

The row reports the empty or missing scan result as a FAIL.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [16. Example Build of FCT Test Case](../16_example_fct.md).

### ping — Wi-Fi ping {#fct-wifi-ping}

**What it does**

Ping across the Wi-Fi link — host to access point, DUT to access point,
or DUT to host — and judge the reachability.

**Fields**

The RF configuration JSON naming the target and the row timeout.

**Pass / Fail / Error**

A ping that answers is a PASS. A ping that times out to the DUT is a
FAIL — the DUT's radio or link is faulty. A host-side route that cannot
be provided is an ERROR (for example `host Wi-Fi AP unavailable on this
adapter`).

**Failure you will actually see**

The row reports the ping timeout as a FAIL, or the host-side message
when the route cannot be provided.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [16. Example Build of FCT Test Case](../16_example_fct.md).

### iperf — Wi-Fi throughput {#fct-wifi-iperf}

**What it does**

Run an iperf3 throughput test over the Wi-Fi link and compare the
measured rate to the plan's expectation.

**Fields**

The RF configuration JSON (server address, duration) and the row
timeout. The host runs the iperf3 server.

The host binary ships inside the bundle: the Windows spec copies
`tools\iperf3` into the package
(`MTK_GUI_windows.spec`, `_internal\tools\iperf3`), so no separate
iperf3 install is needed on the test PC. A PC that runs the exe from a
folder where `tools\iperf3` was deleted reports the platform-side ERROR
described below.

**Pass / Fail / Error**

A throughput at or above the expected rate is a PASS. A rate below it,
or a DUT that cannot be reached, is a FAIL. A host server that cannot
run is an ERROR on the platform side.

**Failure you will actually see**

The row reports the measured rate against the expectation, or the host
server error when it could not start.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [16. Example Build of FCT Test Case](../16_example_fct.md).
