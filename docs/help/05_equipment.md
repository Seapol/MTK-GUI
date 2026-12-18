# Equipment Page

> **Where this chapter sits:** the `Equipment` tab, second workspace page - the
> only place station hardware is configured for the whole application.
> **Read next:** [Instruments](06_instruments.md) for what each instrument is
> and why the rack is built this way, [Station Equipment](07_station_equipment.md)
> for the non-instrument peripherals and the station file.

The page is a clickable block diagram of the rack, wired the way the physical
station is wired: HOST PC and test peripherals on top, the five instruments
below them, the ATE fixture control board, then the DUT. The diagram is
**read-only**: clicking a block opens its `Hardware Info` window. Every edit
entry lives in the left `Hardware Configuration` column.

![Equipment block diagram](images/03_equipment.png)

The page is a splitter: the `Hardware Configuration` list on the left (about
25 %, wide enough for the longest label plus its `Config` button) and the
diagram on the right (about 75 %). The header carries `Zoom Out`, `Zoom In`, the
live percentage, `Fit` and `Reset 100%`.

## Connect an instrument in seven steps

1. Open the `Equipment` tab, find the instrument in the left `Instruments`
   group, e.g. `DAQ973A Mainframe`, and press its **Config** button.
2. Expand `Show instrument information` if you want to confirm you are
   configuring the resource you think you are.
3. In `Connection`, pick the **Interface** and verify or edit the **Address**
   (`Refresh` re-scans and lists the known addresses).
4. Click **Connect** - the round LED turns green with `Connected (virtual)` in
   Virtual mode; in Real mode the window reports
   `Error: instrument not found` (see the note under *Instrument windows*).
5. Click **Test Connection** and read the reply in the `Test Log`, e.g.
   `*IDN? -> Keysight Technologies,DAQ973A,MY01000001,A.01.10` followed by
   `Test Connection -> OK`.
6. Optionally run one simple test (`Measure DCV`, `Read V/I`, …) - the buttons
   are enabled once the window is connected.
7. Close the window, then press `Apply Save Station Config` so interface,
   address and parameters persist in the station file.

**You usually do not need step 4 by hand.** Pressing Run opens every configured
instrument through the engine and hands the live session to the Test Work Flow
page; a failing instrument refuses the run with a dialog naming the check to
make (port / address / power).

## Diagram layers

- **Layer 1 - control**: `HOST PC` (Common Test Platform: ICT / FCT / Flash /
  Reports) in the centre, `Test Peripherals` on the right. Both connect down to
  the instruments over the SCPI control bus (GPIB / USB / LAN).
  `Test Peripherals` lists `Wired & Wireless Network`, `Media Converter`,
  `Display`, `Camera`, `Microphone / Earphone` and `Speaker`, each with its role
  and a status column.
- **Layer 2 - instruments**: `DAQ973A + 2x DAQM908A + DAQM907A`, `U2355A`,
  `N5747A` (each container carries its `DAQM` / `DAQ` / `PSU` badge).
  - `DAQ973A Mainframe` - 6.5-digit DMM, 3 slots, holding `DAQM908A #1`
    (CH101-CH140, TP_P1 - TP_P40), `DAQM908A #2` (CH201-CH240, TP_P41 -
    TP_P80) and `DAQM907A` (totalizer for CLK1, 2 analog outputs, 16-ch
    open-drain DIO).
  - `U2355A` - `Rails Capture` (12 rails, one per DUT power point, 200 Hz per
    channel to a CSV log) and `Counters + DIO` (CTR0/CTR1 for CLK2/CLK3, 24-ch
    DIO to the DUT control IO through level shifters).
  - `N5747A` - 60 V / 12.5 A / 750 W with 4-wire remote sense and its
    `Output & Sense` detail block.
- **Layer 3 - fixture**: the `ATE Fixture Control Board` (driven by DAQM907A
  Port 1/2, external pull-up 42 V / 400 mA, 16 channels, 4 used) and the four
  cells it controls: `Press Cylinder` (output, high = clamp down),
  `Cyl In-Position`, `DUT Presence`, `E-Stop` (inputs, active-low), above the
  star ground plane.
- **Layer 4 - DUT**: `DUT Board` with `Power Nets TP_P1-P80`, `Clock Nets`
  (CLK1 32.768 kHz, CLK2 4 MHz, CLK3 6 MHz), `ADC Input` (TP_ADC0 / TP_ADC1),
  `Main Power Input` (VIN+ / VIN-), `GND Probes` and
  `GPIO Nets TP_GPIO0 - TP_GPIO23`.

Trunk colours say who measures what: blue = DAQM908A R-GND / voltage scan,
orange = U2355A rails tap-off, purple = clocks (907A totalizer + U2355A
counters), green = analog stimulus to the ADC, red = supply power plus the
dashed remote-sense line, grey = ground drops to the star plane, teal = the
GPIO DIO link.

## Driving the diagram

- **Click a block** - opens its read-only `<title> - Hardware Info` window
  (`Specifications` + `Connections`, plus the note
  `Read-only information. Configure this module from the left-hand hardware list.`).
- **Right-click > `Copy Diagram as Image`** - renders the whole diagram to the
  clipboard at 2x scale, confirmed by `Block diagram copied to clipboard`.
- **Zoom** - `Zoom Out` (×0.8), `Zoom In` (×1.25), a live percentage, `Fit` and
  `Reset 100%`; the range is 50 % - 300 %. The diagram auto-fits the whole rack
  whenever the page is shown or resized (≈75 % at the default window size), and
  the auto-fit stops as soon as you zoom manually. Use `Reset 100%` when you
  need true block sizes.

## Instrument windows

`DAQ973A Mainframe`, `U2355A` and `N5747A` open from their left-column `Config`
buttons (the diagram only shows read-only info, also for `DAQM908A #1/#2` and
`DAQM907A`). A window has four group boxes plus a `Test Log`.

**Instrument Information** - read-only identity and specification fields
(model, slots, DMM accuracy, scan speed, interfaces, status), collapsed behind
the `Show instrument information` toggle.

**Parameter Configuration** - editable, persisted with the station file:

```text
DAQ973A   Scan speed (ch/s) = 450   Timeout (ms) = 2000   NPLC = 1.0
U2355A    Sample rate (kSa/s) = 20  Range (V) = 10  Averaging = 1
N5747A    Voltage set (V) = 12.0    Current limit (A) = 2.0
          OVP (V) = 15.0
```

**Connection**:

- **Interface** + **Address** dropdowns. Switching the interface fills the
  matching default VISA-style address, e.g. `GPIB0::9::INSTR`,
  `TCPIP0::192.168.1.10::inst0`,
  `USB0::0x2A8D::0x0101::MY01000001::INSTR`. The address stays editable.
- **Refresh** re-scans the interface and repopulates the list with what it
  finds plus the known defaults, so an instrument plugged in after the window
  opened can be selected without typing its resource string.
- **Connect** / **Disconnect**, **Test Connection** (`*IDN?`), and a round LED
  with a status text: grey `Disconnected`, green `Connected (virtual)`, red
  `Error: instrument not found`.
- In Real mode the window's `Connect` always reports
  `Error: instrument not found - check the interface and address, then try
  again.`; the interface / address / parameters are still saved and are what
  the run uses - the real session is opened by the run itself.
- The footnote states the mode: `Virtual mode - connect / test succeed
  (simulated).` or `Real mode - configure the interface and address of the
  connected instrument.`

**Control & Simple Tests** - one-click actions that feed the `Test Log` in the
lower half of the window, using the values from Parameter Configuration. They
stay disabled until the window is connected:

| Instrument | Buttons |
|---|---|
| DAQ973A | `Measure DCV`, `Measure Ω (1-wire SE)`, `Measure Frequency`, `Self Test` |
| U2355A | `AI Read (12 rails)`, `Counter CTR0 (CLK2)`, `Counter CTR1 (CLK3)`, `DIO Loopback` (bench check of the 24 DIO lines - a wiring verification, not an ICT test), `Self Test` |
| N5747A | `Power ON`, `Power OFF`, `Read V/I` (readback about 1 %), `Self Test` |

**Warning:** the whole `Control & Simple Tests` group is disabled in Manual
Fixture mode - the operator performs every hardware action by hand.

The connect state is page state: closing and reopening the window keeps
`Connected`. Interface, address and parameters are saved to
`Station_Equipment_config.yaml` by `Apply Save Station Config`
([Station Equipment](07_station_equipment.md)); the project YAML keeps only an
import snapshot.

## Hardware Configuration list (left column)

- **Instruments** - `DAQ973A Mainframe`, `U2355A`, `N5747A`, each with a
  connection LED and a `Config` button. The group title row carries `Refresh`
  (query all instrument states) and `Self-Test All` (run every self-test); both
  run in the background and show `Busy…` while working.
  - LED grey = not connected, yellow = connected but self-test not passed,
    green = connected and self-test passed.
- **Fixture** - the `Fixture type:` selector (`ATE` / `Manual`) sits directly
  above the `ATE Fixture Control Board`, so the station type and the fixture
  hardware are configured in one place. The choice applies immediately and is
  written into the station file by `Apply Save Station Config`, so it is
  restored on the next launch.
- **Peripherals** - `Console Configuration`, `Host PC RJ45 Wired Network`,
  `Host PC Wi-Fi Wireless Network`, `Host PC Bluetooth`, `Router` (with an
  `Enable` checkbox) and its `RJ45 Ethernet` / `Wi-Fi AP` entries.

`Console Configuration` edits framing only (baud / data bits / parity / stop
bits / flow control) plus the SSH **DUT Host** / port / user. It deliberately
has **no COM port field**: a COM port is runtime state, chosen in Test Work
Flow > Console, and never written to the project YAML or the station file. The
SSH host is the DUT, not the Host PC. The password starts blank, the eye button
shows / hides it, and it is stored in the OS keyring, never in YAML.

## Host PC and Router network dialogs

- `Host PC RJ45 Wired Network` - `Host PC wired IP`, `Host PC LAN port`,
  `Gateway`.
- `Host PC Wi-Fi Wireless Network` - `Host PC Wi-Fi IP`, `Wi-Fi SSID`,
  `Wi-Fi password`.
- `Host PC Bluetooth` - `Host BT Name`, `Host BT Address`, `DUT BT Name`,
  `DUT BT Address`.
- `Router > RJ45 Ethernet` - `Router IP`, `Gateway`.
- `Router > Wi-Fi AP` - the profile manager (`New`, `Save Profile`, `Delete`,
  `Use Selected`, `Auto Detect Current AP`) around `Router AP SSID` and
  `Router AP password`.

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
- Router Wi-Fi AP: `Auto Detect Current AP` takes the SSID the Host PC is
  currently associated with and stores it as a profile.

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

- Every diagram block - HOST PC, the instrument modules (`DAQM908A #1/#2`,
  `DAQM907A`, the `Rails Capture` / `Counters + DIO` halves, `Output & Sense`),
  the fixture control board and its cells, the DUT groups - opens
  `<title> - Hardware Info` with `Specifications`, `Connections` and the
  read-only reminder.
- `Test Peripherals` shows its `Item` / `Role` / `Interface / Status` table the
  same way.
- The station-level `Auto Detect Host` button in the action bar fills the Host
  PC network / Wi-Fi / Bluetooth fields from this computer and is disabled when
  the station config is read-only.

What each block is for, and its integration status, is
[Station Equipment](07_station_equipment.md).

## Connection status on this page

- The round LED inside each instrument window.
- The LED on the left-column instrument row, which follows the page-level
  connect / self-test state live (grey / yellow / green).
- The status bar does **not** carry instrument lights: instrument state is a
  property of this page. The status bar keeps the run progress, the Shopfloor
  light and the date.

## Relation to Yaml Build

Yaml Build has **no** instrument configuration card any more. All instrument
parameters live here; the project YAML `instruments` module carries the
mirrored values and every workflow step reads them read-only.

## Permissions and modes

- **Operator accounts** cannot open the configuration windows - an information
  box says `Operator account cannot open equipment configuration.` and asks you
  to get `equipment_config` from the supervisor. The `Config` buttons are
  greyed.
- **Manual Fixture mode** blocks the fixture band blocks (control board,
  press / in-position / presence / E-Stop cells) with the notice `Manual
  Fixture mode: no automatic IO control. Perform all fixture actions and
  hardware operations manually.` and disables all IO-control entries in the
  instrument windows.

## Common issues

| Symptom | Cause | Fix |
|---|---|---|
| `Error: instrument not found` on Connect | Real-mode dialog link (no VISA session inside the window) | interface / address / parameters are still saved; fix them here and let the Run open the real session |
| ICT steps `Error`, log says `no instrument gateway connected (Real mode)` | the run had no usable rack setting | check port / address / power here and start the run again - the run opens everything itself |
| `Instrument Rack` dialog refuses the Run | an instrument of the configured rack did not open | fix port / address / power here, then run again |
| Configuration windows refuse to open | Operator account | ask the supervisor for `equipment_config` |
| Fixture blocks show a notice instead of a window | Manual Fixture mode | set `Fixture type:` back to `ATE` here, then `Apply Save Station Config` |
| Diagram too small | auto-fit shows the whole rack | `Zoom In` or `Reset 100%` |
