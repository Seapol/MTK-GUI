# Example Build of ICT Test Case

> **Where this chapter sits:** a worked example that walks the seven nodes with
> ICT enabled and FCT disabled. Read [Yaml Build](09_yaml_build.md) first for the
> page itself; the node pages carry the field detail.
> **Read next:** [Example FCT](16_example_fct.md) for the console / flash side.

This chapter is a step-by-step walkthrough of the shipped ICT example,
`examples/ict_96624/S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml`.
It is a released, ICT-only plan: `Plan scope: ICT only`, four required nodes
locked, revision 1.0.0. Follow Steps 1-6 in order; each Yaml Build step ends
with `Lock & Next →`, and the screenshots below show the expected state after
that step.

The Yaml Build page has seven nodes:

```text
01 Design Input -> (02 Parse nets for ICT || 03 Firmware Config)
-> 04 Station Resources -> (05 Build ICT || 06 Build FCT) -> 07 Apply & Save
```

This walkthrough enables ICT only. Node 03 and node 06 are skipped for this
project (`SKIPPED` in the node-07 upstream list), not filled with dummy rows.

## Prerequisites

- Log in as **Supervisor**. An Operator has no Yaml Build entry and cannot edit
  this plan.
- Have the three Route A files from `examples/ict_96624/`: the Allegro Smart PDF
  `SPF-96624_A.pdf`, the netlist `NET-96624_A.net` and the optional BOM
  `BoM-750-96624.xlsx`.
- Know the station's instrument channels: a PSU, two DAQM908A modules, a
  DAQM907A and a U2355A.

## Step 1 - Design Input

Open **01 - Design Input** and fill the project identity. The example uses:

```text
Product Part #   S32N79-RDB-S
Core ID          96624
FSW Revision     A
700 HW Revision  A
Batch #          EVT (Proto-1)
```

Choose `Route A - SPF + NET + BoM`, enable `Design Files for ICT` and leave
`Pre-Configure for FCT` disabled. The disabled FCT card greys out completely.

![Node 01 with the identity typed, ICT enabled and FCT off](images/15_01_design_input.png)

Press `Import SPF…` first. The import reads the drawing title block into
`Product Part #` and the Core ID from the file name:

![The SPF imported - the title block fills Product Part # and Core ID](images/15_02_spf_imported.png)

The SPF name check compares the drawing title with the Core ID and reports a
mismatch as an advisory warning (`SPF name S32N79-RDB-S does not match Core ID
96624` in this example). It does not block the lock.

Then press `Import NET…` (load only - node 02 does the parsing) and `Import
BOM…`. The BOM is optional; a failure is a warning only.

![All three Route A files imported - SPF, NET and the optional BOM](images/15_03_three_files.png)

Press `Lock & Next →`. Node 01 validates the fields and, for Route A, parses the
netlist before node 02 opens.

## Step 2 - Parse nets for ICT

Open **02 - Parse nets for ICT**. The tables are already filled because node 01
locked. The summary line for the example reads:

```text
Power 82 · SE Clock 20 · GND 4 · Other 2124 · WARNINGS 106 · skipped 0
```

The `Power` table lists every power candidate with its test point, nominal
evidence and `POWER IN` pin list. `WARNINGS` counts net rows with an advisory
warning (a missing test point, a name-only evidence word, a GND split); those
rows still lock. Node 02 records no limits and no impedance values - those are
set later, on the sequence row.

![Node 02 after the netlist was parsed](images/15_04_parse_result.png)

Press `Lock & Next →` when the rows look right. Node 03 is disabled for this
ICT-only project, so the flow goes to node 04.

## Step 3 - Station Resources

Open **04 - Station Resources**. The parse fills the tables with 82 power rows,
20 clock rows and 24 GPIO rows; the operator allocates the ones the plan uses.
The shipped example routes three clock nets (`SXOSC_EXTAL` to the DAQM907A
totalizer, `SXOSC_XTAL` and `EXTAL` to the U2355A counters) and gives 80 of the
82 power rows an impedance / voltage channel; `VREFH_CONN` and
`VREFL_1V5_ADC_SOC` keep only a test point. The current lock requires every
parsed power row to carry a channel (`N power nets not allocated`), so re-locking
this older example asks for those two allocations first.

The nominal values are read-only here; they came from node 02. Node 04 does not
store `Not test` - that field belongs to node 05. The lock refuses while a parsed
power row has no channel (`N power nets not allocated`), and it refuses a project
whose parsed clock nets have no clock allocation at all.

Press `Lock & Next →`. Node 05 and node 06 both unlock, but only node 05 is
needed for this ICT-only project.

## Step 4 - Build the ICT sequence

Open **05 - Build ICT Test Sequence**. The table is seeded from node 04; the
shipped plan carries 34 rows (27 measurements and 7 operations):

```text
#   Step                            Type            Net / TP                Timeout  Not tested
--- Setup ------------------------------------------------------------------------------------
1   Init Instruments                instruments                             5000      [ ]
2   Fixture Ready                   fixture_ready                           5000      [ ]
--- Unpowered measurement --------------------------------------------------------------------
3   R-GND - 12V_DECT_1              R-GND           12V_DECT_1 / C1201.1    5000      [ ]
4   R-GND - 1V2_RGMII_A_AVDDL       R-GND           1V2_RGMII_A_AVDDL / C132.1  5000   [ ]
...
--- Power up ---------------------------------------------------------------------------------
15  DAQ AI Start                    daq_ai_start                            5000
16  Power On DUT                    power                                   5000
17  DAQ AI End                      daq_ai_end                              5000
--- Powered measurement - voltage ------------------------------------------------------------
18  Power Voltage - 12V_DECT_1      Power Voltage   12V_DECT_1 / C1201.1    5000      [ ]
19  Power Voltage - 1V2_RGMII_A_AVDDL  Power Voltage 1V2_RGMII_A_AVDDL / C132.1 5000   [ ]
...
--- Powered measurement - clock --------------------------------------------------------------
30  Clock Hz - EXTAL                Clock Hz        EXTAL / R909.1          5000      [ ]
31  Clock Hz - SXOSC_EXTAL          Clock Hz        SXOSC_EXTAL / C820.1    5000      [ ]
32  Clock Hz - SXOSC_XTAL           Clock Hz        SXOSC_XTAL / C868.1     5000      [ ]
--- Teardown ---------------------------------------------------------------------------------
33  Power Off DUT                   power                                   5000
34  Reset Instruments               reset                                   5000
```

The table columns are `#`, `Step`, `Type`, `Net / TP`, `Limits`, `Instrument`,
`Timeout` and `Not tested`. `Limits` and `Instrument` are read-only references
(the table leaves them blank); double-click a row to open its per-type editor:

- `R-GND`: `Min (ohm)` and `Max (ohm)`.
- `Power Voltage`: `Expected (V)`, `Min (V)` and `Max (V)`.
- `Clock Hz`: the editor labels follow the row's unit: `Expected (kHz)`,
  `ppm`, `Min (kHz)` and `Max (kHz)` for current rows. The shipped 1.0.0
  example predates the kHz builder and still carries `unit: Hz` (the table
  above shows those three rows as `5000` Hz), so their editor labels read
  `(Hz)` until the plan is rebuilt.
- `DAQ AI Start` / `DAQ AI End`: `rate_hz` / `arm_lead_ms` and `window_ms`.
- A delay row: `wait_ms`.

The header buttons are `Add test`, `Delete step`, `Move Up`, `Move Down` and
`Reset to generated order`. The three disabled `Power Voltage` rows in the
example (`VBAT_SENSE`, `VCC_OSC_AUXCLKIN`, `VDD2_LP5X`) carry a ticked
`Not tested` box; a row with `Not tested` is stored in the YAML and skipped at
run time. If every row is `Not tested`, `Lock & Next` is blocked because there
is no executable step.

![Node 05 - the 34-row sequence of the shipped plan](images/15_05_build_ict.png)

Press `Lock & Next →` when the sequence is complete.

## Step 5 - Release

Open **07 - Apply & Save**. The panel is read-only for the nodes 01-06 data; only
`Release revision`, `Release file:` and the MTK Excel path are editable. For this
ICT-only plan the upstream list shows 01, 02, 04 and 05 as `VALID · LOCKED`, 03
and 06 as `SKIPPED`, and the summary says:

```text
4 / 4 required nodes valid + locked
Plan scope: ICT only  (from 01)
Validation: OK
RELEASED · rev-1.0.0
```

![Node 07 - four required nodes valid and locked, scope ICT only, released](images/15_06_apply_save.png)

The file name is
`<Part#>_<CoreID>_<Batch>_HW-<hw>_SW-<sw>_rev-<revision>.yaml`, so the five
node-01 fields plus the revision decide it; `EVT (Proto-1)` becomes
`EVT-Proto-1` in the name only. The shipped file is therefore
`S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml`.

Press `Release`. It checks the required locks, validates, writes the YAML
atomically, reloads it and turns the button into `Re-release`. The `Save Draft`
button is hidden on this node - node 07 only writes releases. If validation
reports a finding, fix the named node and press `Release` again; nothing is
written on a failed check.

## Step 6 - Run the released plan

This step is performed by an Operator (a Supervisor can use the same Run
control). Yaml Build is no longer involved.

1. Open **Test Work Flow**. Load the released YAML if it is not already the
   active project: the header shows the product identity and the project file.
2. Select the **ICT** tab on the left. The table is populated from the released
   sequence: each measurement row shows its `EN` check box, unit, measured
   value, limits and result. The right-hand pane shows the DAQ power-rail
   waveform area with the 12 rail checkboxes.
3. For a bench check without hardware, switch to **Virtual** mode and press
   **Run**. Virtual runs simulate the DUT and prefix every numeric verdict with
   `Virtual` (`Virtual PASS` / `Virtual FAIL`); `IGNORE` rows keep `IGNORE`.
   A `Not tested` row and a runtime skip both report `IGNORE`; there is no
   separate `SKIPPED` result in the run tables.
4. On real hardware, confirm the station is in **Real** mode, the DUT is
   connected to the fixture and the PSU / DAQ channels are available, then
   press **Run**. Rows run top to bottom: setup, unpowered R-GND checks, power
   up, powered voltage checks, clock checks and teardown.
5. After the run, scroll the ICT table to review `Measured` against `Min` /
   `Max` and the final `Result` column. Open **Open DAQ Power Rails** to review
   the captured ramp and click a rail checkbox to show or hide that rail.

![Test Work Flow page after a Virtual ICT run of the 96624 example](images/02_test_workflow.png)

The power-rail chart opens from the ICT tab. It plots the captured rail
waveform; in Virtual mode the chart carries the `VIRTUAL DATA (simulated)`
badge.

![DAQ popup showing the 12-rail waveform from the Virtual ICT run](images/11_power_rails.png)


## What this example shows

- Node 01 decides the project scope; it is not a file browser.
- Node 02 classifies and records nominal values; it does not set limits.
- Node 04 assigns resources; it does not own `Not test`.
- Node 05 owns the sequence rows, their limits, timeouts, order and `Not tested`
  flags.
- Node 07 is the only YAML write, and an ICT-only plan needs four locks, not six.
