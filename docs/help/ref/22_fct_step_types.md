# FCT Step Types

This chapter is the complete reference for the FCT step categories offered by Yaml Build node 06. The categories are grouped in the same order as the step selector: Operation, Console, Message, Transfer, ExternalGui, Wifi and Bluetooth. Use it together with [9. Yaml Build Page](../09_yaml_build.md) and [20. Standard Operations](20_standard_operations.md); the worked example is [16. Example Build of FCT Test Case](../16_example_fct.md).

Each step section keeps the same five headings: **What it does**, **Fields**, **Pass / Fail / Error**, **Failure you will actually see**, and **See also**.

## Operation

The `Operation` category holds the eight sequence-control steps that
drive the rack, the fixture and the DUT power, rather than judging a DUT
reply. They carry an operation name and optional JSON arguments; they
have no keyword judge.

An operation row ends **DONE** when it completes and **ERROR** when the
platform cannot drive it. It never claims a PASS: a standard operation
is not a product test. Two of the eight steps (`DAQ AI Start` /
`DAQ AI End`) belong to the ICT rails capture and are not offered in
node 06.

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

## Console

The `Console` category drives a DUT or host shell over a channel: write
a command, wait for a pattern, then judge the accumulated buffer with
the pass / fail keyword lists.

### serial — Serial console exchange {#fct-console-serial}

**What it does**

Send a command over a serial channel and judge the DUT's reply.

**Fields**

The `Channel` (`ser1` …), the three stages `Wait` / `Send` / `Capture`
with their own enable flags and timeouts, and the `Expect pass` /
`Expect fail` keyword lists (one keyword per line or comma-separated;
`Regex keywords` applies the same mode to both).

**Pass / Fail / Error**

A hit on `Expect pass` is a PASS. A hit on `Expect fail` wins
immediately and is a FAIL. `Expect fail` alone returns PASS when the
capture timeout expires without a hit. A Wait / Send / Capture timeout
is a FAIL, never a PASS. A missing channel is a platform ERROR. Capture
enabled with neither list is refused by `Lock & Next`.

**Failure you will actually see**

`FAIL` with the timeout or the unwanted keyword; `ERROR` only when the
channel cannot be driven.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### ssh — SSH console exchange {#fct-console-ssh}

**What it does**

Send a command over an SSH channel and judge the DUT's reply.

**Fields**

The SSH `Channel` (`ssh1` …), the `Wait` / `Send` / `Capture` stages
with their own enable flags and timeouts, and the `Expect pass` /
`Expect fail` keyword lists.

**Pass / Fail / Error**

The same capture rules as the serial row: a pass hit is PASS, a fail hit
is FAIL immediately, a fail-only capture passes when its timeout expires
without a hit, and any Wait / Send / Capture timeout is a FAIL. A
connection that cannot be made (missing host, refused auth) is a
platform ERROR.

**Failure you will actually see**

`FAIL` on a timed-out stage or unwanted keyword; `ERROR` when the SSH
channel cannot be opened or driven.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### cli — Host command line {#fct-console-cli}

**What it does**

Run a command on the host PC shell and judge its output, for the host
side of a test (a server, a build, a tool).

**Fields**

`Command`, the working directory with `Browse`, the idle timeout
(restarts on every new line of output; the Node 03 default is 60 s), and
the `Capture` stage with the `Expect pass` / `Expect fail` lists. There
is no `Wait` stage.

**Pass / Fail / Error**

With a `Capture` judge, a pass hit is PASS and a fail hit is FAIL. With
no judge the exit code decides: `0` is DONE, non-zero is FAIL
(`command failed`). A timeout (total or idle) is a FAIL. A blank
command is a platform ERROR (`Console.cli row: no command configured`).

**Failure you will actually see**

`FAIL` on a non-zero exit code, a timeout or an unwanted keyword;
`ERROR` only when the row carries no command at all.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

## Message

The `Message` category pauses the run and asks the operator for a
verdict, either as a GUI dialog (`ok` / `yesno` / `gostop`) or as the
same dialog preceded by a wait on a console channel (`*_console`). The
close-window (X) answer is fixed by the engine.

### ok — OK notice {#fct-message-ok}

**What it does**

Show the operator an OK notice and continue when it is acknowledged.

**Fields**

The message body.

**Pass / Fail / Error**

OK — or closing the window (X) — completes the row as DONE. A message
row is a structure step, not a DUT test, so it never claims a PASS.
There is no fail answer for this dialog.

**Failure you will actually see**

Nothing fails on its own; an unresolved OK notice simply leaves the run
waiting.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### yesno — Yes / No question {#fct-message-yesno}

**What it does**

Ask the operator a Yes / No question and record the answer as the
verdict.

**Fields**

The message body.

**Pass / Fail / Error**

Yes completes the row as DONE. No is a FAIL — the DUT did not satisfy
the check — and the run continues. Closing the window (X) is a FAIL.

**Failure you will actually see**

The row lands in FAIL when the operator answers No or closes the dialog.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### gostop — Go / Stop gate {#fct-message-gostop}

**What it does**

Put a Go / Stop gate in the run and stop the whole run immediately when
the operator answers Stop.

**Fields**

The message body.

**Pass / Fail / Error**

Go completes the row as DONE. Stop is a FAIL and aborts the run at
once. Closing the window (X) counts as Stop.

**Failure you will actually see**

The run stops at the gate and the Overall Result records the abort.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### ok_console — OK notice after a console wait {#fct-message-ok_console}

**What it does**

Wait for the expected message on a console channel, then show the
operator an OK notice.

**Fields**

The channel, the wait-for pattern, and the message body.

**Pass / Fail / Error**

OK — or closing the window (X) — completes the row as DONE. The wait
comes first: the pattern must arrive on the channel. A wait timeout is
a FAIL, and a missing channel is a platform ERROR. The notice is
modeless — once the message arrives the run continues and the notice
does not block it.

**Failure you will actually see**

`FAIL` when the wait times out; `ERROR` only when the channel cannot be
bound.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### yesno_console — Yes / No after a console wait {#fct-message-yesno_console}

**What it does**

Wait for the expected message on a console channel, then ask the
operator a Yes / No question.

**Fields**

The channel, the wait-for pattern, and the message body.

**Pass / Fail / Error**

Yes completes the row as DONE. No is a FAIL — the DUT did not satisfy
the check — and the run continues. Closing the window (X) is a FAIL.
The wait comes first: a wait timeout is a FAIL, a missing channel is a
platform ERROR.

**Failure you will actually see**

`FAIL` when the wait times out or the operator answers No / closes the
dialog; `ERROR` only when the channel cannot be bound.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### gostop_console — Go / Stop after a console wait {#fct-message-gostop_console}

**What it does**

Wait for the expected message on a console channel, then put a Go /
Stop gate in the run.

**Fields**

The channel, the wait-for pattern, and the message body.

**Pass / Fail / Error**

Go completes the row as DONE. Stop is a FAIL and aborts the run at
once. Closing the window (X) counts as Stop. The wait comes first: a
wait timeout is a FAIL, a missing channel is a platform ERROR.

**Failure you will actually see**

`FAIL` when the wait times out or the operator answers Stop; `ERROR`
only when the channel cannot be bound.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

## Transfer

The `Transfer` category moves files between the host and the DUT, over
SSH SFTP or over a serial channel. Each row names a local and a remote
path; the medium decides which channel it needs.

### sftp_put — Push a file over SFTP {#fct-transfer-sftp_put}

**What it does**

Copy a file from the host to the DUT over SSH SFTP.

**Fields**

The local path, the remote path, and the SSH channel (or station SSH
settings) the copy uses.

**Pass / Fail / Error**

A completed copy is a PASS. An unbound or unreachable SSH channel, a
channel without SFTP, or a copy that times out is a platform ERROR — the
row never falls back to serial. The DUT is not judged by a file copy.

**Failure you will actually see**

`no usable SSH channel — the SFTP step needs '<ssh1>' connected in the
Console panel`, `channel has no SFTP put_file` / `get_file`, or the SFTP
client's own error, reported as an ERROR.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### sftp_get — Pull a file over SFTP {#fct-transfer-sftp_get}

**What it does**

Copy a file from the DUT to the host over SSH SFTP, optionally removing
the remote copy afterwards.

**Fields**

The local path, the remote path, and the SSH channel (or station SSH
settings) the copy uses.

**Pass / Fail / Error**

A completed copy is a PASS. An unbound or unreachable SSH channel, a
channel without SFTP, or a copy that times out is a platform ERROR — the
row never falls back to serial. The DUT is not judged by a file copy.

**Failure you will actually see**

`no usable SSH channel — the SFTP step needs '<ssh1>' connected in the
Console panel`, `channel has no SFTP get_file`, or the SFTP client's own
error, reported as an ERROR.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### serial_put — Push a file over serial {#fct-transfer-serial_put}

**What it does**

Copy a file from the host to the DUT over a serial channel.

**Fields**

The local path, the remote path, and the serial channel the transfer
uses.

**Pass / Fail / Error**

A completed copy is a PASS. A copy that fails because the DUT side did
not receive it is a FAIL. A serial channel that is not bound is an
ERROR — it never falls back to another medium.

**Failure you will actually see**

The row is an ERROR when no serial console is bound, a FAIL when the
transfer itself does not complete.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### serial_pull — Pull a file over serial {#fct-transfer-serial_pull}

**What it does**

Copy a file from the DUT to the host over a serial channel. Only the
DUT-side base64 staging file is removed; the source file stays on the
DUT.

**Fields**

The local path, the remote path, and the serial channel the transfer
uses.

**Pass / Fail / Error**

A completed copy is a PASS. A copy that fails because the DUT side did
not send it is a FAIL. A serial channel that is not bound is an ERROR —
it never falls back to another medium.

**How it moves the bytes**

The payload is not streamed: the DUT folds the file into fixed-width
base64 lines under `/root/.mtk_pull.b64`, and the host asks for one chunk
at a time (`G <n>` on the console, `Q` to drop the fold again). Each
answer has to carry the expected character count or it is re-requested,
three times, before the row gives up. Two consequences you can see on a
bench:

- Throughput is bounded by the console link, not by the network — an
  86 KB `fat.log` takes about 17 s at 115200 baud.
- A pull that suddenly reports a size mismatch is almost always line
  noise on the console (a dropped character), which is why the chunk is
  retried instead of the whole file.

**Failure you will actually see**

The row is an ERROR when no serial console is bound, a FAIL when the
transfer itself does not complete.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

## ExternalGui

The `ExternalGui` category hands one check to a third-party tool or to
the operator: the flash row can launch the flash GUI, the test row asks
for a Yes / No verdict. A negative answer is a FAIL and aborts the run
immediately.

### flash — Third-party flash GUI {#fct-externalgui-flash}

**What it does**

Open the third-party flash tool for one firmware slot and ask the
operator for a Go / Stop verdict.

**Fields**

The stored firmware slot (`fat` or `oobe`, edited through the
read-only step data / the source plan), the tool path
(`Tool / GUI path` with `Browse`), and the operator prompt.
The step waits for the operator forever (timeout 0).

**Pass / Fail / Error**

Go is a PASS. Stop is a FAIL and aborts the run at once — the flash did
not succeed on the DUT. A tool that cannot be launched is a FAIL
(`flash GUI launch failed: <detail>`), not an ERROR.

**Failure you will actually see**

`Flash Tool Path is not configured for this manual ExternalGui.flash
row` or `flash GUI launch failed: <detail>`; otherwise the run stops at
the flash step and the Overall Result records the abort.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [16. Example Build of FCT Test Case](../16_example_fct.md).

### test — External test GUI {#fct-externalgui-test}

**What it does**

Ask the operator for a Yes / No verdict on a check run outside MTK.
This row does not launch a tool itself; the operator runs the external
check and answers the dialog.

**Fields**

The operator prompt. A Tool / GUI path may be stored on the row as
reference, but this row never launches it.

**Pass / Fail / Error**

Yes is a PASS. No is a FAIL and aborts the run at once — the DUT did
not pass the external check. There is no launch step, so a tool path
cannot turn this row into an ERROR.

**Failure you will actually see**

The run stops at the external step and the Overall Result records the
abort.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [16. Example Build of FCT Test Case](../16_example_fct.md).

## Wifi

The `Wifi` category runs radio checks through the DUT's Wi-Fi interface.
The route is a plan decision: `router` (DUT station ↔ router AP ↔ host
on wired Ethernet) or `host_hotspot` (the host wireless adapter running
as an AP). A plan states the route explicitly; it is only portable to a
station that declares that capability.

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

## Bluetooth

The `Bluetooth` category runs radio checks through the DUT's Bluetooth
interface. Bluetooth is direct only: the host Bluetooth adapter talks to
the DUT with no router or access point in the path.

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
