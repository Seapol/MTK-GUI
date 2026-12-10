# Example Build of ICT Test Case

This chapter is a small, end-to-end ICT walkthrough. It uses the
`A-96624` identity and a small excerpt of its nets so the mechanics fit on
one page; the shipped `examples/ict_96624` plan is larger and may show
different counts.

The Yaml Build page has seven nodes:

```text
01 Design Input -> (02 Parse nets for ICT || 03 Firmware Config)
-> 04 Station Resources -> (05 Build ICT || 06 Build FCT) -> 07 Apply & Save
```

This walkthrough enables ICT only. Node 03 and node 06 are disabled for
this project, so they are skipped rather than filled with dummy rows.

## Prerequisites

- Log in as **Supervisor**. An Operator has no Yaml Build entry and cannot
  edit this plan.
- Have the three Route A files ready: an Allegro Smart PDF, a NET netlist
  and, optionally, a BOM.
- Know the station's instrument channels. The example assumes a PSU, two
  DAQM908A modules, a DAQM907A and a U2355A.

## Step 1 - Design Input

Open **01 - Design Input** and fill the project identity:

```text
Product Part #   A-96624
Core ID         96624
FSW Revision    A
700 HW Revision B
Batch #         EVT (Proto-1)
```

Choose `SPF + NET + BoM`, then import the three files one at a time. The
SPF import fills the title-block fields; the NET import only loads the
netlist; the BOM import is optional. Enable ICT and leave FCT disabled for
this example.

Press `Lock & Next →`. Node 01 validates the fields and, for Route A,
parses the netlist before node 02 opens.

## Step 2 - Parse nets for ICT

Open **02 - Parse nets for ICT**. The tables are already filled because
node 01 locked. Read the summary line, then check the power and clock rows
the example will use:

```text
Power table
VDD_1V8    P3    TP12    1.800    J60.1
VDD_3V3    P4    TP18    3.300    J60.2

Clock / GND table
CLK_32K    SE Clock    TP21    32.768
GND        GND         TP5     -
```

A missing `POWER IN` or `Test Point` is a warning; it does not block the
lock. Node 02 records no limits and no impedance values. Those belong to
node 05.

Press `Lock & Next →` when the rows look right. Node 03 is disabled for
this ICT-only project, so the flow goes to node 04.

## Step 3 - Station Resources

Open **04 - Station Resources** and assign the station:

```text
Power source:      PSU
PSU voltage:       5.0 V
PSU current limit: 2.0 A

VDD_1V8  ->  daqm908a_1:12
VDD_3V3  ->  daqm908a_1:13

CLK_32K  ->  daqm907a:totalizer
```

The nominal values are read-only here; they came from node 02. Node 04
does not store `Not test`; that field belongs to node 05. Rows without a
channel are incomplete, so allocate every power and clock row before
locking.

Press `Lock & Next →`. Node 05 and node 06 both unlock, but only node 05 is
needed for this ICT-only project.

## Step 4 - Build the ICT sequence

Open **05 - Build ICT Test Sequence**. The table is empty on the first
visit. Press `Import Nets`; the button works because the table is empty and
node 04 has power nets.

The import creates the six blocks and the default control template. The
template is placed by block: `SETUP` holds `Init Instruments` and
`Fixture Ready`; `POWER` holds the inlet prompt, `DAQ AI Start`,
`Power On DUT`, `DAQ AI End` and the booted prompt; `TEARDOWN` holds
`Power Off DUT` and `Reset Instruments`. A small example after editing looks
like this:

```text
[SETUP]
1  Init Instruments      Control           -          -          -                   -                   -        -       [ ]
2  Fixture Ready         Control           -          -          -                   -                   -        -       [ ]

[OHM]
3  R-GND VDD_1V8         R-GND             TP12       -          min 30.000 Ω        daqm908a_1:12       1000 ms  -       [ ]

[POWER]
4  MessageGoStop         Standard Op       -          -          12 V inlet          -                   -        -       [ ]
5  DAQ AI Start          Control           -          -          -                   daqm908a_1:12       -        -       [ ]
6  Power On DUT          Control           -          -          -                   psu                  -        -       [ ]
7  DAQ AI End            Control           -          -          -                   daqm908a_1:12       -        -       [ ]
8  MessageYesNo          Standard Op       -          -          DUT booted?         -                   -        -       [x]

[DCV]
9  VDD_1V8               Power Voltage     TP12       1.800 V    1.798 - 1.802 V     daqm908a_1:12       1000 ms  -       [ ]

[CLK]
10 CLK_32K               Clock             TP21       32.768 kHz 32.766 - 32.770 kHz daqm907a:totalizer  1000 ms  -       [ ]

[TEARDOWN]
11 Power Off DUT         Control           -          -          -                   psu                  -        -       [ ]
12 Reset Instruments     Control           -          -          -                   -                   -        -       [ ]
```

What to change:

- `Nominal` can be filled or corrected on node 05. The value is not written
  back to node 02 or node 04.
- `Limits` are optional. A blank side means that side is not compared; both
  sides blank means a successful reading is PASS.
- `Not test` is per row. It skips that row only, is stored in YAML and does
  not warn about other rows.
- `Review` only flags a conflict between an upstream nominal change and a
  manual limit; edit the nominal or limit on node 05 to confirm the row.
- Control rows may be deleted or moved between blocks. Measurement rows
  stay in `OHM`, `DCV` or `CLK` and cannot be deleted.
- An empty `Timeout` means wait indefinitely; use `1000` for one second.

If every row is marked `Not test`, `Lock & Next` is blocked because there is
no executable step. Leave at least one row executable.

Press `Lock & Next →` when the sequence is complete.

## Step 5 - Apply and save

Open **07 - Apply & Save**. Read the preview and target file:

```text
Target file: C:\MTK\config\A-96624_EVT-Proto-1.yaml
Validation: OK
```

Press the padlock. It validates, writes the YAML atomically, reloads it and
locks the node. If validation reports a finding, fix the named node and
press the padlock again. The file is not written on a failed validation.

## Step 6 - Run it

Open **Test Work Flow** and let an Operator run the saved plan. The Yaml
Build page is no longer involved. If a row was skipped, the report shows
`SKIPPED`; it does not distinguish a YAML `Not test` from a runtime
Supervisor override.

## What this example shows

- Node 01 decides the project scope; it is not a file browser.
- Node 02 classifies and records nominal values; it does not set limits.
- Node 04 assigns resources; it does not own `Not test`.
- Node 05 imports once, then edits nominal, limits, timeout, order and
  Not test.
- Node 07 is the only YAML write.
