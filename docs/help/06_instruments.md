# Instruments

> **Where this chapter sits:** reference for the five rack instruments. The
> windows you click are on the [Equipment Page](05_equipment.md); this chapter
> explains what each instrument is, why the rack is built this way, and which
> test rows use it.
> **Read next:** [ICT Step Types](ref/21_ict_step_types.md) for the row-level
> configuration.

## Why this rack

- **One mainframe for the analog screens** - the Keysight DAQ973A carries the
  6.5-digit DMM and three plug-in modules, so impedance, voltage and
  slow-clock measurements share one chassis, one GPIB address and one
  calibration schedule instead of three bench instruments.
- **Channel density with reuse** - two DAQM908A multiplexers give 80
  single-ended channels (CH101 - CH240); one wire pair per net serves both the
  1-wire (single-ended) ohm and the DCV screen (`1-wire Ω then DCV via
  DAQ973A`), which halves the fixture harness compared with one channel per
  measurement.
- **Digital and stimulus on slot 3** - the DAQM907A adds open-drain DIO for the
  fixture actuators, two ±12 V analog outputs for ADC stimulus and a 100 kHz
  totalizer - no separate digital IO instrument.
- **A dedicated waveform recorder** - the U2355A samples rail ramps at up to
  250 kSa/s (16 bit), which a scanning DMM cannot do, and its 6 MHz counters
  take the fast clocks beyond the DAQ973A's 300 kHz frequency function.
- **A system PSU with remote sense** - the N5747A delivers 60 V / 12.5 A /
  750 W with 4-wire sense at the load, so harness drop does not shift the DUT
  supply, plus LAN control and an inhibit input for the safety chain.

The three instrument windows you can open - `DAQ973A Mainframe`, `U2355A` and
`N5747A`, each behind the `Config` button of the Equipment page's `Instruments`
group - edit the parameter values, interface and address, and
`Apply Save Station Config` persists them in the **station file**
(`Station_Equipment_config.yaml`) - see
[Station Equipment](07_station_equipment.md). The project YAML carries a
mirrored copy for reference only. The two DAQM modules have no `Config` entry of
their own (see their sections below).

## DAQ973A Mainframe (DAQM)

![DAQ973A Data Acquisition System - front panel](images/DAQ973A.webp)

![DAQ973A configuration window in the GUI](images/13_inst_daq973a.png)

- **Role** - the 3-slot measurement mainframe: it routes every slot module
  channel to its built-in 6.5-digit DMM (22 bit) and to its frequency function
  (3 Hz - 300 kHz), with auto-calibration compensating internal drift.
- **Key specifications** (Keysight data) - 6.5-digit (22 bit) internal DMM;
  scan up to 450 ch/s; 3 module slots (up to 120 channels); USB, LAN (LXI) and
  GPIB built in; 100 000 non-volatile readings; per-channel Hi/LO alarm limits
  plus 4 TTL alarm outputs; AC/DC volts and current, resistance to 1000 MΩ,
  frequency / period, temperature (thermocouple / RTD / thermistor), diode,
  capacitance.
- **Configure** - `Scan speed (ch/s)` 450, `Timeout (ms)` 2000, `NPLC` 1.0
  (integration time per reading: higher = quieter but slower - raise it for
  noisy R-GND readings).
- **Connects to the PC** - `GPIB0::9::INSTR` (LAN / USB also available); all
  three slot modules share this address.
- **In the tests** - `Measure Ω (1-wire SE)` behind every R-GND row,
  `Measure DCV` behind Power Voltage, `Measure Frequency` for slow clock rows.
- **Reference** -
  [Keysight DAQ973A](https://www.keysight.com/us/en/product/DAQ973A/data-acquisition-system-usb-lan-gpib.html)

## DAQM908A Multiplexer x2 (DAQM)

![DAQM908A 40-channel multiplexer module - relay matrix](images/DAQM908A.png)

![DAQM908A module parameter window (reference capture of the internal module dialog class - not reachable from the current Equipment page)](images/14_inst_daqm908a.png)

- **Role** - two 40-channel single-ended multiplexers (slots 1 and 2): the
  switching matrix that lands one net at a time on the mainframe DMM.
- **Key specifications** (Keysight data) - 40 single-ended channels per module;
  single-wire switching for common-low applications; scan up to 100 ch/s;
  channels rated 300 V; the module low is isolated from earth and may float to
  300 V; every two-wire internal measurement except current is supported.
- **Station build** - CH101-CH140 (module 1) and CH201-CH240 (module 2); each
  channel maps to one fixture test point (TP_P1 - TP_P80); the DMM function is
  a 2-wire resistance then a DCV screen.
- **Configure** - there is **no `Config` entry** for a module: the Equipment
  page lists only `DAQ973A Mainframe`, `U2355A` and `N5747A`, and clicking a
  module block on the diagram opens read-only `Hardware Info`. The dialog in the
  reference capture belongs to the internal module class and is not reachable
  from the current page; its values (`Wire mode` `1-wire (single-ended)`,
  `Bias source` off) are class defaults, not saved station data. The
  net -> channel assignment comes from the Yaml Build allocation.
- **Connects to the fixture** - the module terminal block is wired 1:1 to the
  fixture test points through the harness.
- **In the tests** - R-GND Shorts and Power Voltage rows; `Scan CH101 - CH140`
  and `Relay Self Test` verify the relay matrix.
- **Reference** -
  [Keysight DAQM908A](https://www.keysight.com/us/en/product/DAQM908A/40-channel-single-ended-multiplexer-module-for-daq970a-daq973a.html)

## DAQM907A Multifunction (DAQM)

![DAQM907A multifunction module](images/DAQM907A.webp)

![DAQM907A module parameter window (reference capture of the internal module dialog class - not reachable from the current Equipment page)](images/15_inst_daqm907a.png)

- **Role** - slot 3 module for digital and stimulus work: it drives the fixture
  actuators, stimulates analog test points and counts pulses on one
  earth-referenced module.
- **Key specifications** (Keysight data) - 16 bits of digital I/O (two 8-bit
  ports); 100 kHz gated totalizer, 26-bit resolution (about 45 minutes at full
  speed before overflow); two ±12 V analog outputs plus two voltage / current
  sensing channels.
- **Station build** - open-drain digital outputs rated 42 V / 400 mA per line;
  totalizer input -> CLK1; analog outputs 2 x 16 bit, 15 mA/ch.
- **Configure** - no `Config` entry exists for this module either: its block on
  the diagram opens read-only `Hardware Info`, and the reference capture's
  values (`Totalizer gate (s)` 1, `AO0 (V)` / `AO1 (V)` setpoints) are class
  defaults that are not written to the station file.
- **Connects to the fixture** - the open-drain lines drive clamp `press`,
  `inpos` feedback and the `estop` chain; AO0 / AO1 land on analog test points
  (the factory plan stimulates `TP_ADC` with ±12 V); the totalizer input takes
  fixture pulse sources (CLK1).
- **In the tests** - the `Fixture Ready` verdict (the signals above) and, when
  a plan uses them, the AO stimulus channels.
- **Reference** -
  [Keysight DAQM907A](https://www.keysight.com/us/en/product/DAQM907A/multifunction-module-for-daq970a-daq973a.html)

## U2355A USB DAQ (DAQ)

![U2355A configuration window](images/16_inst_u2355a.png)

- **Role** - waveform recorder: acquires the power-rails up sequence and
  measures the fast clocks.
- **Key specifications** - analog input 16 bit, ±10 V, 250 kSa/s aggregate;
  counters 2 x 0.1 Hz - 6 MHz; 24 TTL DIO in two roles (digital output /
  digital input); backup AO 2 x 12 bit ±10 V.
- **Configure** - `Sample rate (kSa/s)` 20, `Range (V)` 10, `Averaging` 1; the
  capture window and rail set live in the project YAML (max 12 capture nets)
  and in the waveform Properties dialog.
- **Connects to the PC** - USB
  (`USB0::0x2A8D::0x3018::MY30180001::0::INSTR`).
- **Connects to the fixture** - analog inputs sense the critical rails (one
  channel per rail), counters take the fast clock taps (CLK2 / CLK3), and the
  24 TTL DIO lines reach the DUT control-IO nets through the station level
  shifters. The DAQM907A open-drain DIO stays the fixture-control pool and is
  never offered as a DUT GPIO pool.
- **DIO capability** - the same 24 channels carry both directions, chosen by
  the standard operation:
  - Capacity is 24 channels. Nets beyond capacity stay classified but get no
    channel (the summary shows e.g. `gpio=24 (+4 over capacity)`).
  - The bench buttons on the Equipment page (`DIO Loopback`) exercise the bank
    as a wiring check; they are not part of a test plan.
- **In the tests** - the `DAQ AI Start` / `DAQ AI End` pair (CSV + AI review)
  and Clock Hz rows above 300 kHz.

## N5747A System Power Supply (PSU)

![N5747A configuration window](images/17_inst_n5747a.png)

- **Role** - the DUT power source, switched by `Power On DUT` / `Power Off
  DUT`.
- **Key specifications** - 60 V / 12.5 A / 750 W; 4-wire remote sense at the
  load; LAN (LXI) + USB + GPIB; J1 analog program and RI/FLT inhibit.
- **Configure** - `Voltage set (V)` 12.0, `Current limit (A)` 2.0, `OVP (V)`
  15.0 (the window shows whatever the station file saved - the screenshot
  station runs a 3.0 A limit); the sequence editor's `Power On DUT` dialog edits
  the same setpoints per run.
- **Connects to the PC** - LAN `TCPIP0::192.168.1.20::inst0` (USB / GPIB also
  available).
- **Connects to the fixture** - the output feeds the fixture power blades with
  4-wire sense wired **at the load**; J1 can be wired into the station safety
  chain.
- **In the tests** - `Power On DUT` / `Power Off DUT`, `Read V/I` readback
  (about 1 %).

## Resource map

| Resource | Instrument | Pool | Used by |
|---|---|---|---|
| 1-wire Ω + DCV via DAQ973A | DAQM908A #1 / #2 | CH101 - CH240 (80 ch) | R-GND, Power Voltage |
| Rail capture | U2355A analog inputs | AI01 - AI12 (12 ch) | DAQ AI power-rails capture |
| Slow-clock frequency | DAQ973A frequency function | 3 Hz - 300 kHz | Clock Hz (RTC crystals) |
| Fast-clock counters | U2355A counters | CTR0 / CTR1, 0.1 Hz - 6 MHz | Clock Hz above 300 kHz |
| Fixture DIO | DAQM907A open-drain outputs | DIO01 - DIO16 (42 V / 400 mA) | `Fixture Ready` |
| Analog stimulus | DAQM907A AO0 / AO1 | ±12 V, 15 mA/ch | bench `AO Output` button only - no test row |
| Pulse counting | DAQM907A totalizer | CLK1, 0 - 100 kHz | pulse sources |
| DUT control IO | U2355A TTL DIO | DIO01 - DIO24 | bench `DIO Loopback` button only - no test row |
| DUT power | N5747A | 60 V / 12.5 A / 750 W | Power On / Off DUT |

## How the tests use the instruments

- **R-GND** - the DAQM908A closes the net's crosspoint and the DAQ973A reads
  resistance against the row Min limit (when the plan sets one); `NPLC` trades
  noise against scan speed.
- **Power Voltage** - the same channel pair is reused for DCV after
  `Power On DUT`; every rail is judged against its Min / Max window.
- **Clock Hz** - slow clocks go through the DAQ973A frequency function, fast
  clocks through the U2355A counters; the net -> resource mapping comes from
  the Yaml Build allocation ([steps/04 Station Resources](steps/04_station_resource.md)).
- **Power rails (DAQ AI)** - the U2355A records AI01 - AI12 while the N5747A
  ramps the DUT; the capture becomes the CSV log and the waveform with its AI
  review ([Test Work Flow](04_test_workflow.md#power-rails-up-sequence)).
- **Control IO** - the 24 TTL DIO lines are wired and can be exercised from the
  U2355A bench buttons (`DIO Loopback`), but the 01-07 flow generates **no GPIO
  test row**: neither ICT nor FCT contains one.

## Wiring rules

- Keep the sense wires at the load; harness drop otherwise shifts every
  voltage reading.
- Route analog sense pairs away from the PSU current path.
- Label both harness ends with the channel / test-point name - the Yaml Build
  allocation must match the physical mapping exactly, or a passing board maps
  to the wrong net.

## Configuring and connecting

Configure interface, address and parameters in one of the three reachable
instrument windows (`DAQ973A Mainframe`, `U2355A`, `N5747A`) on the
[Equipment Page](05_equipment.md), press `Connect` then `Test Connection`, and
persist with `Apply Save Station Config`. You can skip the manual connect: Run
opens every configured instrument itself and hands the live session to the run.
Real mode never simulates: an instrument that cannot be opened refuses the Run
with the `Instrument Rack` dialog, and a measurement without a gateway reports
`Error` with the reason in the Event Log.
