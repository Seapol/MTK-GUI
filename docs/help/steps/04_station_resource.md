## 04 · Station Resources

> Node 04 of the seven-node [Yaml Build](../09_yaml_build.md) wizard. Previous: [03 Firmware Config](03_firmware_config.md). Next: [05 Build ICT Test Sequence](05_build_ict_sequence.md).

Node 04 lays the test plan out against one station. It is one scrollable
panel: a sticky header, an `ATE FIXTURE` / `POWER` row, one full-width
`ICT` card with tabs, an `FCT` group holding the folded `CONSOLE` /
`NETWORKING` bars, and the bottom summary.

![Node 04 panel - the station resource layout](images/steps_04_station_resource.png)
The capture shows the shipped 96624 plan against the demo station: the red
requirements strip is genuine - 82 parsed power nets need more R-GND and
voltage points than the two 40-point DAQM908A modules provide.

Node 04 answers one question: **which station resource carries this
project**. It does not decide whether ICT or FCT runs (node 01 owns that),
it does not own test limits and it does not own `Not test` (node 05 owns
both).

### Capability versus project data

- **Station capability is read-only.** The instrument rack, the fixture,
  the modular instrument channels and the bench peripheral availability
  come from the Equipment page and
  `Station_Equipment_config.yaml`. Node 04 mirrors them, never edits them.
- **Project assignment is editable.** The power source, the PSU
  voltage/current, the net→channel rows, the clock resource, the rail AI
  channels, the Wi-Fi path and the three `Use` flags are project data and
  are edited here.
- **Nominal values are read-only here.** They pass down from node 02.
  Node 05 is the only place that may change a nominal after it reaches the
  ICT sequence.
- **`Not test` is not a node 04 field.** It belongs to node 05 and is
  stored in the ICT sequence, not in the station assignment.

### Before you start

- Nodes 02 and 03 are locked (both are prerequisites of this node).
- The station file is loaded. Node 04 loads it when the node opens; the
  header's `Refresh from Station` re-reads it on demand. If you have
  unsaved edits, Refresh asks first and keeps your project values either
  way.

### What you see

1. **The sticky header** carries one mono plan / station line, a
   `Refresh from Station` button, the match strip and the red
   requirements strip. The match strip shows fixture type, rail / clock
   counts and instrument capacity.
2. **`ATE FIXTURE` and `POWER`** share the first row. `ATE FIXTURE` shows
   the eight fixture signals and ports (read-only). `POWER` holds the
   source radios, the PSU voltage (0.1 V step) and current limit
   (0.05 A step), the fixture relay and the prompt lines. The prompt
   lines are the Go / Stop messages the operator sees at run time.
3. **`INSTRUMENTS`** is the instrument block inside the header page. Its
   `Check availability` button reads the enabled instruments' status and
   prints one read-only line. In Virtual mode every instrument answers
   available. The check is **not** a completion gate: it does not lock
   the editor, does not enter `validate()`, does not mark the project
   dirty, and does not block `Lock & Next`.
4. **`ICT`** is one full-width card with three tabs:
   - `Power nets` - `Net / Test Point / Nominal (V) / Channel`, one row per
     parsed net (82 in the shipped 96624 plan); the table scrolls inside;
   - `Clocks` - `Net / Test Point / Nominal (kHz) / Resource`;
   - `Rails` - `Rail / Nominal (V) / AI channel (U2355A) / Move`.
   The nominal and channel are resource facts. **No Min/Max, no R-GND
   threshold and no ppm window are edited here; node 05 owns all limits.**
   Node 02 is the upstream owner of the nominal and test point: a fresh
   open fills them, and a changed 02 parse rebuilds the 04 rows plus the
   power/rail channel allocation instead of keeping stale assignments.
5. **`FCT`** groups the two folded bars `CONSOLE` and `NETWORKING`.
   Clicking a bar expands it in place. `CONSOLE` is the serial / SSH setup
   summary and opens the Equipment page. `NETWORKING` holds:
   - `Host / DUT identity` - `Host IP`, `Host BT MAC` and `DUT target`
     are read-only station mirrors; `DUT MAC` is an optional project field;
   - `Wi-Fi path` - `Bench router` (default: Host PC → Router → DUT) or
     `Host PC hotspot` (Host PC → DUT). A Router `NOT AVAILABLE` state is
     a warning only; MTK never falls back automatically;
   - `Peripheral use` - `Use Wi-Fi`, `Use Bluetooth`, `Use Router`, each
     shown with its station state. Bluetooth and Console are fixed
     Host PC ↔ DUT links. There is no DUT serial console entry here.
6. **The bottom bar** shows the plan-parameter summary (DUT power, power
   nets, clocks, rails) and any note. The wizard's own chrome (`Back`,
   padlock, `Help`, `Save Draft`, `Lock & Next`, `Exit`) lives on the node
   window, not inside the panel.

### Example

```text
Power source:      PSU
PSU voltage:       12.0 V
PSU current limit: 3.0 A

Power net:         1V2_RGMII_A_AVDDL
Test point:        C132.1
Nominal:           1.200 V   (read-only, from node 02)
Channel:           DAQM908A #1 CH101

Clock net:         SXOSC_EXTAL
Test point:        C820.1
Nominal:           32.768 kHz (read-only, from node 02)
Resource:          DAQM907A TOT

Rail:              1V2_RGMII_A_AVDDL
Nominal:           1.200 V
AI channel:        U2355A AI01
Order:             1
```
The channel spellings come from the station file. If the station cannot
provide a requested resource, node 04 draws the red requirements strip;
the plan is still saved, but Test Work Flow preflight refuses to start
with the same list.

### Station requirements diff

When the plan uses a resource the station cannot provide (a PSU plan on an
adapter-only station, a PSU that is not present, not enough R-GND or
voltage points, a peripheral the station lacks), node 04 draws a red strip
listing every missing item as `code: message`. Saving is never blocked - a
plan may be prepared on station A for station B. The node 04 flow card
carries a red `N missing` badge, and Test Work Flow's Run preflight refuses
to start with the same list in a `Station Requirements` box. A router that
is not available is a warning and does not switch the Wi-Fi path.

### Check before you lock

- A power-on source is selected.
- Every power and clock row is allocated to a channel / resource.
- Adapter power needs the fixture relay channel, or both prompts.
- The rail rows have their AI channel and no duplicate assignment.
- The instrument check is **not** on this list; run it for information,
  not as a gate.

### If the node refuses to lock

- `Not complete: power-on source not selected` - pick the source in
  `POWER`.
- `Not complete: <n> power nets not allocated` / `Not complete: <n> clock
  nets not allocated` - assign the missing channels or resources.
- `Not complete: adapter power needs the fixture relay or a prompt` - set
  the relay channel or both prompts.
- `Not complete: no main power input confirmed` / `two ways share <net>` -
  confirm one input way; two ways may not name the same net.
- `Not complete: node 04 has no power allocation - node 02 parsed <n> nets` -
  the parse produced candidates but no rows were allocated.
- `Not complete: clock <net>: <n> kHz does not fit <resource>` - move the
  clock to a totalizer (0-100 kHz) or counter (0.1 Hz-6 MHz).
- `Not complete: fixture port address malformed` - use a valid DAQM port
  address such as `301` / `302`.

### Where the limits live

Node 04 stores only the nominal voltage / frequency and the channel
assignment. Node 05 owns the actual limits: `R-GND ≥ V_PSU / I_limit`
(default 30 Ω when the PSU values are absent), `Power Voltage ±0.1 %`,
and `Clock ±50 ppm`. Edit them on the 05 rows, not here.
