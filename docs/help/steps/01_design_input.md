## 01 · Design Input

> Node 01 of the seven-node [Yaml Build](../09_yaml_build.md) wizard. Next: [02 Parse nets for ICT](02_parse_nets.md).

This is the entry point. You define the project identity, choose one ICT
input route, import that route's files, and enable the FCT test types.
Every later node reads what you enter here.

![Design Input panel](images/06_yaml_design_input.png)

### Before you start

* Have the Allegro Smart PDF (SPF) and the netlist (NET) ready; the BOM is
  optional.
* Know the `Batch #` - it is required and becomes part of the release file
  name. The dropdown carries `EVT (Proto-1)`, `DVT (Proto-2)`,
  `PVT (Pilot-1)`, `Ramp-up (Pilot-2)`, `MP (Production)`,
  `Deviation (DRQ)`, `R&R (Return&Rework)` and `Customized`.
* Decide whether this project needs ICT, FCT, or both. At least one must
  be enabled.

### Steps

1. Fill `Product Part #`, `Core ID`, `FSW Revision`, `700 HW Revision`
   and `Batch #`.
2. In `Design Files for ICT`, pick one route: `Route A - SPF + NET + BoM`,
   `Route B - ICT Excel Spreadsheet (Traditional)` or
   `Route C - MTK ICT Excel Sheet`.
3. For `Route A - SPF + NET + BoM`, press `Import SPF…`, then `Import NET…`, then
   `Import BOM…` when you have one. The status lines read `SPF: …`,
   `NET: …`, `BOM: …`.
4. For `Route B - ICT Excel Spreadsheet (Traditional)`, press
   `Import ICT Excel…`.
   The workbook is validated before it is recorded: the `RESULTS` sheet
   must carry the `STATIC IMPEDANCE TEST`, `VOLTAGE MEASUREMENTS` and
   `FREQUENCY MEASUREMENTS` blocks, plus the test-point and `Nominal`
   columns node 02 reads. A rejected workbook writes nothing.
5. For `Route C - MTK ICT Excel Sheet`, press `Import MTK ICT Excel Sheet…`.
6. In `Pre-Configure for FCT`, pick `DUT Board Software` and tick the test
   types. A `linux` DUT offers `Console serial (serial / SSH)`,
   `Serial file transfer`, `SSH SFTP`, `Message dialogs`, `Wi-Fi (RF)` and
   `Bluetooth (RF)`; `bare_metal` offers console, message, Wi-Fi and
   Bluetooth; `slave_daughter` offers message only. `Select all` and
   `Select none` are shortcuts. The `Assets`
   button beside `Enable` opens the generated project `assets/` folder;
   it stays grey with the tooltip `Generate Project Folder first` until
   the folder exists.
7. Optional but needed for a Linux DUT FCT: press `Generate Project Folder`
   (enabled once the five identity fields are filled) and confirm the
   `Generate Project Folder` dialog - see the next section.
8. Press `Lock & Next  →` when the node is complete; the wizard resolves
   the route-specific successor internally.

### Generate Project Folder

The `Generate Project Folder` button sits at the bottom of the Project
Information card. Pressing it opens the Node 01 modal preview:

- **Project folder** is read-only and auto-generated as
  `projects\<Core ID>_<Product Part #>_<FSW Revision>`. It holds project
  files, YAML and assets only - no runs or DUT logs.
- **Assets folder** defaults to `<project>\assets`. Use `Browse...` to point
  elsewhere. `Copy built-in assets template into this folder on create` is
  on by default for a `linux` DUT; uncheck it to create an empty `assets\`
  folder. Linux DUT assets are copied to `/root/fct_assets` during FCT;
  bare-metal and ICT-only boards do not need them.
- **DUT report folder** defaults to `<work>\DUT_Reports\<Core ID>\runs`.
  Use `Browse...` to pick another folder or `Default` to restore that path.
  The path is stored in the project YAML as `dut_report_folder`; each run
  creates its own run-id sub-folder there.
- **Preview** shows the resulting three columns - project files only, assets
  and DUT reports - and updates as the fields change.
- `Create Project Folder` creates the folder and `project.json`. If the project
  folder already exists, nothing is overwritten and the saved paths are
  reused. `Cancel` closes the dialog without changes.

Once the folder exists, the `Assets` button beside the FCT `Enable` checkbox
becomes active (before that it is grey with the tooltip
`Generate Project Folder first`).

### Example

```
Product Part #   S32N79-RDB-S
Core ID         96624
FSW Revision    A
700 HW Revision A
Batch #         EVT (Proto-1)

ICT route:      Route A - SPF + NET + BoM
Files:          SPF-96624_A.pdf, NET-96624_A.net, BoM-750-96624.xlsx

FCT:            linux DUT
Test types:     Console serial (serial / SSH), Serial file transfer,
                SSH SFTP, Message dialogs, Wi-Fi (RF), Bluetooth (RF)
```
The example is a Route A project. Replace the file names and FCT types
with the real project's values; do not copy the sample identity into a
production YAML.

### Check before you lock

* At least one of ICT / FCT is enabled.
* The required product fields are filled and `Batch #` is not empty.
* The selected ICT route carries its files: all three Route A files, the
  ICT Excel workbook, or the MTK ICT sheet.
* Locking node 01 also parses the Route A netlist, so node 02 opens with
  its tables already filled.

### If the node refuses to lock

* `At least one of ICT / FCT must be enabled` - turn one of the two blocks
  back on.
* `Product Part # is required` (or `Core ID`, `FSW Revision`,
  `700 HW Revision`) - fill the named field.
* `Batch # is required` - enter the lot name.
* `SPF, NET and BoM are all required` - import the missing Route A file.
* `Route B workbook rejected` - the ICT Excel workbook lacks a required
  block/column or the impedance/voltage net sets do not match; fix the
  workbook and import again.
* `ICT Excel Spreadsheet is required` / `MTK ICT Excel Sheet is required`
  - import the workbook of the selected route.
