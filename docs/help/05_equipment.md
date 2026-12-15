# Equipment Page

> **Where this chapter sits:** the `Equipment` tab, second workspace page - the
> only place station hardware is configured for the whole application.
> **Read next:** [Instruments](06_instruments.md) for what each instrument is
> and why the rack is built this way, [Station Equipment](07_station_equipment.md)
> for the non-instrument peripherals and the station file.

The page is a clickable block diagram of the rack, wired the way the physical
station is wired: HOST PC and test peripherals on top, the five instruments
below them, the ATE fixture control board, then the DUT. Clicking any named
block opens its own window - instrument windows configure, the rest document.

![Equipment block diagram](images/03_equipment.png)

The page splits 25 % left (Hardware Configuration list) / 75 % right (diagram);
the diagram opens at 75 % zoom with a `Fit` button.

## Connect an instrument in seven steps

1. Open the `Equipment` tab and click the instrument block, e.g.
   `DAQ973A Mainframe`.
2. Check `Instrument Information` to be sure you are configuring the resource
   you think you are.
3. In `Connection`, pick the **Interface** and verify or edit the **Address**.
4. Click **Connect** - the round LED turns green and the matching status-bar
   LED (`DAQM` / `DAQ` / `PSU`) lights up.
5. Click **Test Connection** and read the `*IDN?` reply in the `Test Log`,
   e.g. `Keysight Technologies,DAQ973A,MY01000001,A.01.10` followed by
   `Test Connection -> OK`.
6. Optionally run one simple test (`Measure DCV`, `Read V/I`, …).
7. Close the window, then press `Apply Save Station Config` so the interface,
   address and parameters persist in the station file.

**You usually do not need step 4 by hand.** Pressing Run opens every
configured instrument itself (one Event Log line per instrument) and hands the
live session to the Test Work Flow page; a failing instrument refuses the run
with a dialog naming the check to make (port / address / power). Connecting
here first is still the fastest way to debug a rack.

## Diagram layers

- **Layer 1 - control**: `HOST PC` (Common Test Platform: ICT / FCT / Flash /
  Reports) in the centre, `Test Peripherals` on the right (Wi-Fi, Bluetooth,
  router, media converter, display, camera, mic, earphone, speaker). Both
  connect down to the instruments over the SCPI control bus (GPIB / USB / LAN).
- **Layer 2 - instruments**: `DAQ973A + 2x DAQM908A + DAQM907A`, `U2355A`,
  `N5747A`.
  - `DAQ973A Mainframe` - 6.5-digit DMM, 3 slots, holding `DAQM908A #1`
    (CH101-CH140, TP_P1 - TP_P40), `DAQM908A #2` (CH201-CH240, TP_P41 -
    TP_P80) and `DAQM907A` (totalizer for CLK1, 2 analog outputs, 16-ch
    open-drain DIO).
  - `U2355A` - `Analog Inputs` (12 critical rails, about 20 kSa/s per channel
    to CSV) and `Counters + DIO` (CTR0/CTR1 for CLK2/CLK3, 24-ch DIO to the
    DUT control IO through level shifters).
  - `N5747A` - 60 V / 12.5 A / 750 W with 4-wire remote sense and its
    `Output & Sense` detail block.
- **Layer 3 - fixture**: the `ATE Fixture Control Board` (driven by DAQM907A
  Port 1/2, external pull-up 42 V / 400 mA, 16 channels, 4 used) and the four
  cells it controls: `Press Cylinder` (output, high = clamp down),
  `Cyl In-Position`, `DUT Presence`, `E-Stop` (inputs, active-low).
- **Layer 4 - DUT**: `DUT Board` with `Power Nets TP_P1-P80`, `Clock Nets`
  (CLK1 32.768 kHz, CLK2 4 MHz, CLK3 6 MHz), `ADC Input`, `Main Power Input`
  (VIN+ / VIN-), `GND Probes` and `GPIO Nets TP_GPIO0 - TP_GPIO23`.

Trunk colours say who measures what: blue = DAQM908A R-GND / voltage scan,
orange = U2355A rails tap-off, purple = clocks (907A totalizer + U2355A
counters), green = analog stimulus to the ADC, red = supply power plus the
dashed remote-sense line, grey = ground drops to the star plane.

## Driving the diagram

- **Click a block** - opens its window; the cursor becomes a hand and every
  block carries the tooltip `Click to configure`.
- **Right-click > `Copy Diagram as Image`** - renders the whole diagram to the
  clipboard at 2x scale, confirmed by `Block diagram copied to clipboard`.
- **Zoom** - `Zoom Out`, `Zoom In`, a live percentage and `Reset 100 %`;
  steps of 25 % / 20 %, range 10 % - 1000 %. On open and on resize the diagram
  auto-fits the whole rack; the auto-fit stops as soon as you zoom manually.
  Use `Reset 100 %` when you need true block sizes.

## Instrument windows

Clicking `DAQ973A Mainframe`, `DAQM908A #1`, `DAQM908A #2`, `DAQM907A`,
`U2355A` or `N5747A` opens four group boxes plus a `Test Log`.

**Instrument Information** - read-only identity and specification fields
(model, slots, DMM accuracy, scan speed, interfaces, status).

**Parameter Configuration** - editable, persisted with the station file:

```
DAQ973A   Scan speed (ch/s) = 450   Timeout (ms) = 2000   NPLC = 1.0
DAQM908A  Wire mode = 2-wire        Bias source = off
DAQM907A  Totalizer gate (s) = 1    AO0 (V) = 0.0  AO1 (V) = 0.0
U2355A    Sample rate (kSa/s) = 20  Range (V) = 10  Averaging = 1
N5747A    Voltage set (V) = 12.0    Current limit (A) = 2.0
          OVP (V) = 15.0
```

**Connection**:

- **Interface** + **Address** dropdowns. Switching the interface fills the
  matching default VISA-style address, e.g. `GPIB0::9::INSTR`,
  `TCPIP0::192.168.1.10::inst0`, `USB0::0x2A8D::0x0101::MY01000001::INSTR`.
  The two DAQM modules connect `via DAQ973A` (slots 1 / 2 / 3 on `GPIB0::9`)
  and have no address of their own.
- **Refresh** re-scans the interface and repopulates the list with what it
  finds plus the known defaults, so an instrument plugged in after the window
  opened can be selected without typing its resource string.
- **Connect** / **Disconnect**, **Test Connection** (`*IDN?`), and a round LED
  with status text: grey `Disconnected`, green `Connected (virtual)`, red
  `Error: no hardware (demo)`.

**Control & Simple Tests** - one-click actions that feed the `Test Log` in the
lower half of the window, using the values from Parameter Configuration:

| Instrument | Buttons |
|---|---|
| DAQ973A | `Measure DCV`, `Measure 2-wire Ω`, `Measure Frequency`, `Self Test` |
| DAQM908A #1 / #2 | `Scan CH101 - CH140` / `Scan CH201 - CH240`, `Relay Self Test` |
| DAQM907A | `DIO Write`, `DIO Read`, `Totalizer (CLK1)`, `AO Output` |
| U2355A | `AI Read (12 rails)`, `Counter CTR0 (CLK2)`, `Counter CTR1 (CLK3)`, `DIO Loopback` (bench check of the 24 DIO lines - a wiring verification, not an ICT test) |
| N5747A | `Power ON`, `Power OFF`, `Read V/I` (readback about 1 %) |

**Warning:** the whole `Control & Simple Tests` group is disabled in Manual
Fixture mode - the operator performs every hardware action by hand.

**Warning:** a build without the VISA layer fails every real connect with
`Error: instrument not found (demo build has no VISA layer)`. In Virtual mode
`Connect` and `Test Connection` succeed on a simulated link and the window
shows `Virtual mode - connect / test succeed (simulated).`

The connect state is page state: closing and reopening the window keeps
`Connected`. Interface, address and parameters are saved to
`Station_Equipment_config.yaml` by `Apply Save Station Config`
([Station Equipment](07_station_equipment.md)); the project YAML keeps only an
import snapshot.

## Hardware Configuration list (left column)

- **Instruments** - `DAQ973A Mainframe`, `U2355A`, `N5747A`, each with a
  `Config` button and a real VISA `*IDN?` probe. Nothing unimplemented gets a
  placeholder row.
- **Fixture** - the `Fixture type:` selector (`ATE` / `Manual`) sits directly
  above the `ATE Fixture Control Board`, so the station type and the fixture
  hardware are configured in one place.
- **Peripherals** - `Console Configuration`, `Host PC RJ45 Wired Network`,
  `Host PC Wi-Fi Wireless Network`, `Host PC Bluetooth`, `Router`
  (`RJ45 Ethernet`, `Wi-Fi AP`).

`Console Configuration` edits framing only (baud / data / parity / stop / flow)
plus the SSH **DUT Host** / port / user. It deliberately has **no COM port
field**: a COM port is runtime state, chosen in Test Work Flow > Console, and
never written to the project YAML or the station file. The SSH host is the DUT,
not the Host PC. The password starts blank, the eye button shows / hides it,
and it is stored in the OS keyring, never in YAML.

## Host PC and Router network dialogs

- `Host PC RJ45 Wired Network` - `Host PC wired IP`, `Host PC LAN port`,
  `Gateway`.
- `Host PC Wi-Fi Wireless Network` - `Host PC Wi-Fi IP`, `Wi-Fi SSID`,
  `Wi-Fi password`.
- `Host PC Bluetooth` - `Host BT Name`, `Host BT Address`, `DUT BT Name`,
  `DUT BT Address`.
- `Router` - `RJ45 Ethernet` (`Router IP`, `Gateway`) and `Wi-Fi AP`
  (`Router AP SSID`, `Router AP password`).

Host PC dialogs carry `Auto Detect`; Wi-Fi and Bluetooth also carry `Scan`.
`Auto Detect` is read-only and fills only fields owned by that dialog:

- RJ45: wired IPv4, LAN port, default gateway.
- Wi-Fi: Wi-Fi IPv4 and the currently associated SSID.
- Bluetooth: Host BT Name and Host BT Address. Windows offers the known /
  paired device list and labels it `known`; it never claims to list nearby
  devices the OS cannot enumerate.
- Router RJ45: `Router IP` and `Gateway` are filled from the Host PC default
  gateway **only when the Host PC is routed through this Router**; otherwise
  the fields stay unchanged and the result line says `Host PC is not routed
  through this Router`. Router passwords are never auto-filled.
- Router Wi-Fi AP: takes the SSID the Host PC is currently associated with.

Both platforms probe a real wired adapter: macOS reads
`networksetup -listallhardwareports` plus `ifconfig`, skips an inactive
Ethernet port and takes the router of the active wired service; Windows reads
`Get-NetIPConfiguration` and falls back to `ipconfig`. Virtual switches
(Hyper-V, VPN, TAP, Bluetooth PAN) are ignored. A wired port without IPv4 stays
blank - no address is fabricated.

Wi-Fi has three separate controls: `Auto Detect` reports the current
association, `Scan` lists the SSIDs the Host PC can see, `Connect` joins the
selected SSID, waits up to 15 s for DHCP, then fills `Host PC Wi-Fi IP`. The
filter narrows the scanned list but the SSID field stays editable, so a hidden
network can be typed. `Connect` uses the `Wi-Fi password` field and never runs
as a side effect of `Scan` or `Auto Detect`.

Bluetooth has one DUT target: `DUT BT Name` + `DUT BT Address`; `Scan` fills
the candidate list, selecting a row fills both fields, and the fields stay
editable for a device that is not listed.

The probes run off the UI thread, so the window stays responsive. A field that
is not detected keeps the operator's text, and the result line states exactly
which fields changed or asks you to fill them by hand. `Auto Detect` / `Scan` /
`Connect` only edit the form - press `OK`, then `Apply Save Station Config` to
persist. These station-side Wi-Fi values are the same values the DUT script
reads.

## Read-only blocks

- `Flash / Debug Probes` and `Test Peripherals` open a table with `Item` /
  `Role` / `Interface / Status`.
- HOST PC, the fixture board, the fixture cells, the DUT groups and the
  instrument detail blocks open a read-only form of their specification.

These windows carry `Demo mode - no hardware connected.` and a `Close` button.
What each block is for, and its integration status, is
[Station Equipment](07_station_equipment.md).

## Connection status indicators

- The round LED inside each instrument window.
- The status-bar `Instruments:` row with three lights - `DAQM` (DAQ973A + 2x
  DAQM908A + DAQM907A), `DAQ` (U2355A), `PSU` (N5747A); green connected, grey
  disconnected, red error, full name and state on hover. The LEDs follow this
  page's connect / disconnect live and are never force-green: even in Virtual
  mode the operator connects and the LEDs follow that state.

## Relation to Yaml Build

Yaml Build has **no** instrument configuration card any more. All instrument
parameters live here; the project YAML `instruments` module carries the
mirrored values and every workflow step reads them read-only. Connection and
test results mirror to the shared status hub and the status-bar LEDs.

## Permissions and modes

- **Operator accounts** cannot open the configuration windows - an information
  box asks you to get `equipment_config` from the supervisor.
- **Manual Fixture mode** blocks the fixture band blocks (control board,
  press / in-position / presence / E-Stop cells) and disables all IO-control
  entries in the instrument windows.

## Common issues

| Symptom | Cause | Fix |
|---|---|---|
| `Error: no hardware (demo)` on Connect | build has no VISA layer | use Virtual mode for a simulated link |
| `No instruments are configured` on Run | nothing configured on this page | configure interface / address here, then run again |
| ICT steps `Error`, log says `no instrument gateway connected (Real mode)` | the run had no rack session | check port / address / power here and start the run again - the run connects everything itself |
| Configuration windows refuse to open | Operator account | ask the supervisor for `equipment_config` |
| Fixture blocks show a notice instead of a window | Manual Fixture mode | switch fixture type at login |
| Diagram too small | auto-fit shows the whole rack | `Zoom In` or `Reset 100 %` |
