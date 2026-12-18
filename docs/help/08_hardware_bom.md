# Hardware BoM

> **Where this chapter sits:** no GUI page - it is the parts list the rack on
> the [Equipment Page](05_equipment.md) is built from.
> **Read next:** [Instruments](06_instruments.md) for why these models,
> [Station Equipment](07_station_equipment.md) for how the station is stored.

Every item states whether it is **Must** (the reference plan cannot run
without it) or **Optional** (needed only when the product plan uses that
feature), and which test rows consume it.

## Instruments

| Item | Qty | Role | Used by | Status |
|---|---|---|---|---|
| Keysight DAQ973A mainframe | 1 | 3-slot mainframe, 6.5-digit (22-bit) DMM, frequency function 3 Hz - 300 kHz | R-GND, Power Voltage, slow Clock Hz | **Must** |
| Keysight DAQM908A multiplexer | 2 (slots 1-2) | 40-ch single-ended multiplexer each, Ω then DCV reuse | R-GND, Power Voltage | **Must** |
| Keysight DAQM907A multifunction | 1 (slot 3) | 16-ch open-drain DIO, 2 x ±12 V AO, 100 kHz totalizer | `Fixture Ready`, CLK1 totalizing, AO stimulus when a plan uses it | **Must** |
| Keysight U2355A USB DAQ | 1 | 16-bit AI, 250 kSa/s aggregate; 2 counters 0.1 Hz - 6 MHz; 24 TTL DIO | `DAQ AI Start` / `DAQ AI End` capture, Clock Hz above 300 kHz | **Must** |
| Keysight N5747A system PSU | 1 | 60 V / 12.5 A / 750 W, 4-wire remote sense | `Power On DUT` / `Power Off DUT` | **Must** |

All five are mandatory for the reference plan: the ICT stage (impedance ->
voltage -> clocks -> rails) touches every one of them. The two DAQM908A modules
are the 80 voltage / Ω points (CH101-CH240); the DAQM907A and the U2355A cover
the digital, stimulus and waveform work.

## Peripherals

The Equipment page groups the non-instrument hardware as `Test Peripherals`:
`Wired & Wireless Network`, `Media Converter`, `Display`, `Camera`,
`Microphone / Earphone`, `Speaker`.

| Item | Qty | Role | Used by | Status |
|---|---|---|---|---|
| Test AP / Wi-Fi router | 1 | known SSID + credentials for the DUT WLAN (`Wired & Wireless Network`) | `Wi-Fi Scan / Ping / iPerf` rows | **Must** for products with Wi-Fi |
| Bluetooth reference device | 1 | headset / peer the DUT must discover | `Bluetooth RSSI / Pair / Tone` rows | **Must** for products with BT |
| USB-to-serial adapter(s) | per DUT | DUT debug console for operator and scripts | `Console Serial` rows | **Must** |
| Ethernet router / switch | 1 | DUT LAN + iPerf throughput | `Console SSH`, throughput rows | Optional |
| HDMI display | 1 | visual output check (`Display`) | `Message Yes / No` display checks | Optional |
| Camera module | 1 | CSI-MIPI camera check (`Camera`) | visual checks | Optional |
| Microphone / earphone | 1 | audio path check (`Microphone / Earphone`) | audio checks | Optional |
| Speaker | 1 | audio output check (`Speaker`) | audio checks | Optional |
| Media converter (T1/T1S) | 1 | telecom media tests (`Media Converter`) | - | Optional |

Optional rows map to product-specific FCT steps: a plan without the matching
step never touches the hardware, so the item can be left off that station.

## Cables and accessories

| Item | Qty | From -> To | Used by | Status |
|---|---|---|---|---|
| GPIB cable | 1 | HOST PC GPIB controller -> DAQ973A `GPIB0::9` | every DAQ973A / DAQM908A / DAQM907A measurement | **Must** (or LAN / USB) |
| USB cable | 1 | HOST PC -> U2355A (`USB0::0x2A8D::0x3018::...`) | rail capture, fast clocks | **Must** |
| LAN cable | 1 | HOST PC -> N5747A (`TCPIP0::192.168.1.20::inst0`) | DUT power control | **Must** (or GPIB / USB) |
| USB-GPIB controller | 1 | HOST PC USB -> GPIB bus | the DAQ973A link, unless the PC has a PCIe GPIB card or uses LAN | **Must** |
| Fixture harness (mux) | 1 set | DAQM908A #1 / #2 terminal blocks -> fixture test points TP_P1 - TP_P80, one wire per net | impedance + voltage routing | **Must** |
| AI sense harness | 1 | U2355A AI01 - AI12 -> rail sense points at the fixture | rail waveform | **Must** |
| Fixture control wiring | 1 set | DAQM907A DIO01 - DIO16 (+ AO0 / AO1 where used) -> fixture actuators and analog test points | `Fixture Ready`, AO stimulus | **Must** |
| PSU power + sense wiring | 1 set | N5747A output + 4-wire sense -> fixture power blades, sense **at the load** | DUT power integrity | **Must** |
| Serial console cable(s) | per DUT | HOST PC COM port -> DUT debug UART | FCT console rows | **Must** |

The 24 U2355A TTL DIO lines reach the DUT control-IO nets through the station
level shifters. They are wired for bench checks, not for a production test row:
the plan builder generates no GPIO test row.

## Test fixture

- **Fixture probe board** - pogo-pin board, 80 pinhole pins, single-point star
  ground plane; power net points TP_P1 - TP_P80 (**Must**).
- **ATE fixture control board** - driven by DAQM907A Port 1 / 2 (4 of 16
  channels used): clamp `press`, `inpos`, DUT presence, E-Stop chain (**Must**
  for ATE mode; in Manual mode the operator performs every action by hand and
  no IO control is wired).
- **Fixture mechanics** - clamps / press cylinder + E-Stop button (**Must** in
  ATE mode).

## HOST PC requirements

- **OS** - Windows 11 Pro x64 for the production station; the GUI also runs on
  macOS for development.
- **Software** - MTK GUI plus the host CLI tools your FCT rows call. `iperf3`
  ships in the package (`tools/iperf3`, Windows build); `lswifi` and the
  flashing tool are installed on the station - see
  [Windows Build, Deployment and Station Rollout](18_windows_deployment.md).
- **Ports** - 1 x USB for the U2355A, 1 x GPIB controller (or LAN / USB for the
  DAQ973A), 1 x LAN for the N5747A and router, one COM port per DUT console
  channel.
- **Display** - a Full-HD display is recommended: the three-column pages
  (Equipment, Yaml Build) are laid out for that width and scroll on smaller
  screens.

## BoM by test feature

Use this to strip a station down for a reduced plan:

| Feature | Instruments | Peripherals | Notes |
|---|---|---|---|
| R-GND | DAQ973A + DAQM908A x2 | fixture harness | stop policy `Stop if any R-GND short` |
| Power Voltage | DAQ973A + DAQM908A x2 + N5747A | PSU + sense wiring | needs the DUT powered |
| Clock Hz | DAQ973A (slow) and/or U2355A (fast) | clock taps at the fixture | per-net resource from the node 05 allocation |
| Rail capture | U2355A + N5747A | AI sense harness | `DAQ AI Start` / `DAQ AI End`, CSV + AI review |
| FCT console rows | - | USB-to-serial adapter(s) | `Console Serial` / `Console SSH` rows |
| Flash FAT / OOBE *(optional)* | flash tool (CLI or GUI) | - | `Firmware Flash` row, configured in node 03 Firmware Config; only when the board is not pre-flashed |
| FCT Wi-Fi | - | test AP | `Wi-Fi Scan / Ping / iPerf` rows |
| FCT Bluetooth | - | BT reference device | `Bluetooth RSSI / Pair / Tone` rows |
| Reports / logs | - | - | local files on the HOST PC |
