## 02 · Parse nets for ICT

> Node 02 of the seven-node [Yaml Build](../09_yaml_build.md) wizard. Previous: [01 Design Input](01_design_input.md). Next: [03 Firmware Config](03_firmware_config.md).

This node classifies the ICT nets into **Power**, **SE Clock**, **GND**
and **Other**. It also records the test point, the nominal voltage or
frequency, the evidence source and the operator's `POWER IN` declaration.
Node 05 later imports the result; node 02 does not own limits.

![Parse nets for ICT](images/07_yaml_parse_nets.png)

### Before you start

- Node 01 is locked with a Route A netlist (`SPF + NET + BoM`) - locking
  it already runs the first parse.
- On `Route B - ICT Excel Spreadsheet (Traditional)` and
  `Route C - MTK ICT Excel Sheet`, this node is a read-only preview: the
  `Parse nets` and `Auto sort power nets` buttons are hidden, the Other table
  stays visible but greyed with a route note (`Route B has no NET file, so no
  net can be enumerated as Other` / `Route C is the applied MTK sheet - only
  limits can be edited, on node 05`).
- The project's power/clock/GND names and nominal values are the values
  node 04 and node 05 will read. Check them here before locking.

### What the tables contain

- `Power` table: `Net Name`, `Tree Position`, `Test Point`, `Nominal`,
  `Evidence`, `POWER IN`.
- `Clock & GND` table: `Net Name`, `Class`, `Test Point`, `Nominal`,
  `Evidence`.
- `Other` table: `Net Name`, `Category`, `Evidence` (Route A only).
`Test Point` accepts only TP / CP names. `POWER IN` may name a connector,
jumper, test point or CP. A missing `POWER IN` or `Test Point` produces a
warning, not a lock failure.

### Steps

1. Read the summary line under the tables, for example
   `Power 82 · SE Clock 20 · GND 4 · Other 2124 · WARNINGS 106 · skipped 0`.
2. Review the `Power` and `Clock & GND` rows. Correct the `Test Point`,
   `Nominal` and `POWER IN` values that the parser marked as weak or
   missing.
3. Move a net between groups with its `Category` dropdown. No re-parse is
   needed for that.
4. Use `Auto sort power nets` to sort the Power block by the schematic power
   tree (input → DCDC/LDO → chip rails); the row arrows still move a single
   net by hand.
5. Press `Parse nets` only when the NET file changed outside the tool; the
   run shows a percentage bar with the parser stages.

### Example

```text
Power table
VDD_1V8    P3    TP12    1.800    J60.1
VDD_3V3    P4    TP18    3.300    J60.2

Clock / GND table
CLK_32K    SE Clock    TP21    32.768
GND        GND         TP5     -

Other table
PCIE_TX0   Other       -
```
The example shows the shape of a Route A result. The nominal values are
voltage in V and clock frequency in kHz. Node 02 records no impedance
nominal; node 05 owns impedance limits.

### Check before you lock

- The Power, SE Clock, GND and Other counts match the source netlist.
- Power rows that will feed node 04 have a test point and a `POWER IN`
  declaration.
- Clock rows have a nominal frequency, or an intentional blank that the
  engineer will resolve on node 05.
- DNP parts have left the Power bucket after the BOM was applied.

### If the node refuses to lock

- `Parse failed: …` - the netlist could not be read. The warning names the
  file (`File: <path>`); re-import the NET file on node 01, then press
  `Parse nets` again.
- A red `NOM?` or `REVIEW` status is a warning to inspect, not a lock
  failure. Confirm the value manually or leave it for node 05.
- On Route B / Route C, the node opens read-only; go back to node 01 if
  the workbook itself is wrong.
