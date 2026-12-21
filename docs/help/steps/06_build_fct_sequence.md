## 06 · Build FCT Test Sequence

> Node 06 of the seven-node [Yaml Build](../09_yaml_build.md) wizard. Previous: [05 Build ICT Test Sequence](05_build_ict_sequence.md). Next: [07 Apply & Save](07_apply_save.md).

Node 06 authors the FCT sequence. Firmware rows imported from node 03 run
wherever they are placed in the table; a project that ships pre-flashed
(the shipped FRDM-IMX93 plan) simply carries no flash row:

```text
ICT test sequence → FCT sequence (firmware rows optional) → report
```

![Node 06 panel - sequence table, selected step form, Run variables and keyword tables](images/steps_06_build_fct.png)
The left side is the sequence table. The right side is the complete
editor for the selected row. A step is authored once and is executed by
the Test Work Flow FCT tab.

![FCT test sequence](images/16_01_fct_sequence.png)

### Before you start

- Node 04 is locked. Nodes 05 and 06 unlock together from Node 04.
- Node 03 is configured when the sequence carries firmware rows.
- Know which console channel each console / console-message row uses.
- Know the evidence for every judged console row. A row that enables
  Capture without any Pass / Fail expectation is refused before the
  node can lock; a Wait-only or Send-only row is a structure step and
  ends as DONE.

### The six-column table

The main table shows only the information needed to scan a sequence:

| Column | Meaning |
|---|---|
| `#` | 1-based execution order. It is recalculated after Move up / Move down. |
| `Step` | The step name. A firmware row keeps the Node 03 item name. |
| `Type` | The operator-facing type label, for example `Console Serial`, `Host PC Terminal`, `Firmware Flash`, `SFTP Push`, `Wi-Fi Scan`. |
| `Channel` | The console channel (`ser1`, `ser2`, `ssh1`, …). It is blank for rows that do not use a console. |
| `Stop on fail` | Off by default. On = a FAIL or ERROR in this row stops the run immediately, like the main Stop button; only configured teardown rows still run. |
| `Not test` | The row is published and shown in Test Work Flow as disabled, then skipped at run time. It follows the Node 05 / FCT Enable rule. |
A sequence whose rows are **all** marked `Not test` is refused: nothing
would run.
Everything else lives in the right-side editor, not in the table:
command / pattern / timeout / RF JSON / transfer paths / operator
message / resource / raw step JSON. The collapsible
`Step data (read-only, all fields)` panel shows the complete stored
step, including fields that have no dedicated widget.

### Add, import and reorder

1. `Add Step` opens two groups:
   - `Standard operations` — the nine structure rows:
     `Init Instruments`, `Reset Instruments`, `Fixture Ready`,
     `Power On DUT`, `Power Off DUT`, `Message OK`,
     `Message Yes / No`, `Message Go / Stop`, `Delay`.
   - The seven categories with their 27 FCT atoms.
2. `Import Flash` imports **all** Node 03 firmware items, in Node 03
   order, in one action. There is no single-item flash insert. A
   firmware row keeps an item snapshot; the source of truth stays on
   Node 03, so editing Node 03 and importing again refreshes the
   snapshot.
3. `Import from Console capture` appends or inserts the console-annotation
   drafts.
4. `Delete`, `Duplicate`, `Move up` and `Move down` operate on the
   selected row. The `Step data (read-only, all fields)` checkbox under the
   editor shows the complete stored step, including fields without a widget.
A firmware row's name comes from Node 03. Duplicate firmware names are
allowed because the firmware item id is the identity. Duplicate
non-firmware step names are refused.

### The eight editor templates

| Template | Covers | Right-side fields |
|---|---|---|
| Operation | Init / Reset Instruments, Fixture Ready, Power On / Off, Delay | Common Type, Delay ms, argument JSON, timeout (hidden for Delay) |
| Console serial / SSH | `Console.serial`, `Console.ssh` | Channel, Wait / Send / Capture stages, per-stage timeouts, regex / case flags |
| Console CLI | `Console.cli` (`Host PC Terminal`) | Command, working directory with Browse, timeout, idle-timeout flag, Capture stage |
| Message | 6 message atoms (plain and `(Console)`) | Message body; console variants add Channel, Wait pattern, text to send |
| Transfer | SFTP Push / Pull, Serial Push / Pull | Local path, Remote path. No timeout field: the copy runs to completion. A YAML multi-file bundle shows a read-only `N file(s)` tag and is edited in the source plan, not here. |
| ExternalGui | Firmware Flash, External Test GUI | Operator prompt; Tool / GUI path with Browse. A blank path means the operator confirms the flash manually (or the row falls back to the Equipment Flash Tool Path). Imported Node 03 GUI items show Tool / Prompt read-only. |
| Wi-Fi | Scan, Ping, iPerf | RF config JSON, timeout, Capture |
| Bluetooth | RSSI, Pair, Tone | RF config JSON, timeout, Capture |
The 27 FCT atoms are:

```text
Operation (6)   Init Instruments · Reset Instruments · Fixture Ready
                Power On DUT · Power Off DUT · Delay
Console (3)     Console Serial · Console SSH · Host PC Terminal
Message (6)     Message OK · Message Yes / No · Message Go / Stop
                Message OK (Console) · Message Yes / No (Console)
                Message Go / Stop (Console)
Transfer (4)    SFTP Push · SFTP Pull · Serial Push · Serial Pull
ExternalGui (2) Firmware Flash · External Test GUI
Wi-Fi (3)       Wi-Fi Scan · Wi-Fi Ping · Wi-Fi iPerf
Bluetooth (3)   Bluetooth RSSI · Bluetooth Pair · Bluetooth Tone
```
`DAQ AI Start` and `DAQ AI End` are ICT-only operations and are not
offered here.

### Console wait / send / capture

A Console serial, Console SSH or Host PC Terminal row can run three
stages, in order. Each stage has its own enable flag and timeout.
1. **Wait** — wait for a pattern. A timeout is a **FAIL** (the prompt
   never arrived). Timeout `0` means wait forever; the operator uses
   Stop to end it.
2. **Send** — send the text to the console. A send timeout is a FAIL.
3. **Capture** — judge the console output:
   - `Expect fail` wins immediately, including when it appears in the
     same output batch as an `Expect pass` hit.
   - `Expect pass` returns PASS on the first hit, whether or not
     `Expect fail` is also configured. A row that must keep watching
     for a later unwanted message can opt in with
     `params.hold_pass_until_timeout: true`; at the capture timeout the
     held PASS is returned if no fail appeared.
   - `Expect fail` alone returns PASS when the timeout expires and the
     unwanted message never appeared.
   - Neither configured: the row is a setup row (`DONE`), not a test.
   - Capture enabled with no `Expect pass` / `Expect fail` is refused
     by `Lock & Next`; disable Capture for a setup row instead.
   - When a capture row fails, Event Log also prints one compact FAIL
     summary line: the full matched fail line for an unwanted message,
     or the last output lines for a timeout. The DUT report still
     keeps the complete log.
`Expect pass` / `Expect fail` accept one keyword per line or a
comma-separated list. Capture needs at least one of the two before the
node can lock; Capture-disabled rows remain structure steps. `Regex keywords` applies the same mode to both
lists. Capture timeout is independent of the other stages. `0` /
blank means wait forever; the operator Stop button ends the run.
The Console CLI template uses one **idle timeout** instead of a total
wall time: the timer restarts on every new line of output. A CLI
firmware flash therefore uses its Node 03 idle timeout (default 60 s).

### Message rows

`Message OK`, `Message Yes / No` and `Message Go / Stop` are operator
structure rows, not DUT tests:
- a completed positive answer is **DONE**;
- `Yes / No` with **No** is FAIL; the run continues;
- `Go / Stop` with **Stop** is FAIL and stops the run;
- a message row has no timeout; it waits for the operator. `Message
  OK (Console)` first waits for its console pattern, then shows the
  dialog.
`External Test GUI` is also operator-driven and has no timeout. It
shows the prompt and records the operator's PASS / FAIL decision.
The ExternalGui editor exposes an operator prompt and a Tool / GUI
path with `Browse`. A blank path does not launch a tool: the row waits
for the operator's PASS / FAIL confirmation. If the row is not an
imported Node 03 item and the Equipment Flash Tool Path is configured,
that path is used as the fallback.

### Imported firmware rows

`Import Flash` creates one row per Node 03 item, in Node 03 order.
- **CLI item**: the row runs the Node 03 command in its Node 03
  working directory and judges the Node 03 pass / fail keywords. The
  timeout is the Node 03 idle timeout (default 60 s). No separate
  operator confirmation is added unless the Node 03 item has an
  operator message.
- **GUI item**: the executable comes from the Equipment
  `HOST PC ▸ Flash Tool Path` at run time; if that path is blank, the
  path stored on the Node 03 item is used. The Node 03 item supplies
  the prompt and identity. The operator clicks PASS / FAIL after the
  flash. There is no timeout; the dialog stays until the operator
  answers. If both paths are blank, the row is a manual flash
  confirmation.
- A firmware row is not edited as a copy. Its Name / Category / Type /
  Tool / Prompt are read-only; Parameters stay on Node 03. Re-import to
  refresh the snapshot.

### Result semantics

Every step ends in exactly one of four states:

| State | Meaning | Counts as a product test? |
|---|---|---|
| `DONE` | The step completed correctly. Standard operations, delay, message prompts and send-only console rows end here. | No |
| `PASS` | A judged test found the expected evidence. | Yes |
| `FAIL` | A judged test found unwanted evidence, or a required wait / capture timed out. | Yes |
| `ERROR` | The platform could not execute the step (missing channel, missing hook, invalid configuration). | No |
A row marked `Not test` is published disabled and is **IGNORE** in the
report.
The DUT report's overall result is derived from the rows:
- any FAIL / ERROR → **FAIL**;
- otherwise any PASS → **PASS**;
- no PASS and no FAIL, only DONE / IGNORE → **IGNORE**.
`IGNORE` means the sequence completed structure steps but did not test
the DUT. It is neither PASS nor FAIL and must not be shipped as a
passed unit.

### Example: console command with a judge

```text
Name          Boot prompt
Type          Console Serial
Channel       ser1
Wait          login:
Send          root
Expect pass   #
Expect fail   Login incorrect
Stop on fail  off
```

### Example: imported firmware rows

```text
Name          FAT image
Type          Firmware Flash
Channel       -
Stop on fail  off
Not test      off
```
The tool path, command, working directory, pass / fail keywords and
operator message all come from the Node 03 item. Use `Import Flash`
rather than typing a copy.

### Run variables (read-only)

Node 06 copies static values from the Node 04 Station Resource and the
live Test Work Flow Console ports into a read-only `Run variables`
table at the first FCT step of a run. The values are frozen for that
run and are never written into the project YAML. Use the double-brace
form `{{name}}` in the selected-step fields; do not use a shell `$VAR`
or a Windows `%VAR%`.

#### Supported variables

| Token | Meaning | Source used by Node 06 |
|---|---|---|
| `{{host_ip}}` | Host PC IP used by DUT-side commands | Host PC wired IP; falls back to Host PC Wi-Fi IP |
| `{{host_wired_ip}}` | Host PC wired IP | Host PC RJ45 |
| `{{host_wifi_ip}}` | Host PC Wi-Fi IP | Host PC Wi-Fi |
| `{{router_ip}}` | Router Ethernet IP | Router Ethernet `router_ip` / `gateway` |
| `{{ssid}}` | AP SSID the DUT joins | Router AP SSID; falls back to Host hotspot SSID |
| `{{password}}` | AP password; masked in the table | Router AP / Host hotspot password |
| `{{router_ap_ssid}}` | Explicit Router AP SSID | Router AP |
| `{{router_ap_password}}` | Explicit Router AP password; masked | Router AP |
| `{{bt_name}}` | DUT Bluetooth name | Alias of `{{dut_bt_name}}` |
| `{{dut_bt_name}}` | DUT Bluetooth name | Station Resource DUT Bluetooth |
| `{{dut_bt_addr}}` | Static expected DUT Bluetooth address | Station Resource / project-plan expected address; not read from each board |
| `{{host_bt_name}}` | Host PC Bluetooth adapter name | Host PC Bluetooth adapter |
| `{{host_bt_addr}}` | Host PC Bluetooth adapter address | Host PC Bluetooth adapter |
| `{{dut_wifi_ssid}}` | DUT Wi-Fi SSID | DUT Wi-Fi group |
| `{{dut_wifi_interface}}` | DUT Wi-Fi interface | DUT Wi-Fi group |
| `{{dut_ssh_ip}}` | DUT SSH IP | DUT SSH group; falls back to the first SSH console channel host |
| `{{dut_ssh_user}}` | DUT SSH user | DUT SSH group; falls back to the first SSH console username |
| `{{ser1_port}}` | SER1 local COM port | Test Work Flow Console SER1 runtime port |
| `{{ser2_port}}` | SER2 local COM port | Test Work Flow Console SER2 runtime port |
| `{{ser3_port}}` | SER3 local COM port | Test Work Flow Console SER3 runtime port |
| `{{ser4_port}}` | SER4 local COM port | Test Work Flow Console SER4 runtime port |
`ser1_port` ... `ser4_port` come from the Port combo on the Test Work Flow
Console popup (`SER1` ... `SER4`, opened from the `Console` button inside the
`FCT` tab). They are runtime-only: the selected COM
port is not saved in the station file or project YAML. Select the port on
the Console popup before starting the run. `password` and
`router_ap_password` are shown as `••••••`. A value with no configured
source shows `<not configured>`; fill Node 04 or select the Console port
and reopen Node 06 if a required value is blank. The table contains only
static values. Per-board dynamic values (a MAC or Bluetooth address read
from each DUT) are not supported yet; they need the future preflight
variable step.

#### Configure a Node 06 step

1. Select the COM port on each Test Work Flow `SER1` ... `SER4` tab.
   Fill the Host PC, Router, DUT Bluetooth, DUT Wi-Fi and DUT SSH groups
   in Node 04. Open Node 06 and select a row.
2. Type a token in the field that carries the value, or select a row in
   `Run variables` and use `Copy {{variable}}`.
3. `Insert into command` inserts at the cursor in the active editor:
   Console serial/SSH -> `Send`; Console CLI -> `Command`;
   Transfer -> `Local path`; ExternalGui -> `Prompt`. For `Wait`,
   `Expect pass`, `Expect fail`, `Remote path`, flash command or RF JSON,
   use `Copy {{variable}}` and paste manually.
4. `Lock & Next` refuses any token that is not in the table; `{{dut_report}}`
   is a runtime token and is allowed.
5. Values are resolved at run time. The authored YAML keeps the token,
   not the resolved value.

#### Examples

Console serial, using the Host PC IP as the ping target:

```text
Name          Ping Host PC
Type          Console Serial
Channel       ser1
Wait          login:
Send          ping -c 3 {{host_ip}}
Expect pass   3 packets received
Expect fail   Network is unreachable
```
Console SSH, joining the Router AP:

```text
Name          Join Wi-Fi AP
Type          Console SSH
Channel       ssh1
Send          nmcli dev wifi connect "{{ssid}}" password "{{password}}"
Expect pass   successfully connected
Expect fail   No network with SSID
```
Console CLI on the Host PC, reaching the DUT over SSH:

```text
Name          DUT Bluetooth identity
Type          Host PC Terminal
Command       ssh {{dut_ssh_user}}@{{dut_ssh_ip}} "hcitool dev"
Expect pass   hci0
Expect fail   No such device
```
CLI flash firmware, using the selected SER1 local port:

```text
Name          FAT image over SER1
Type          Console CLI
Command       flash_tool.exe --port {{ser1_port}} --image fat.bin
```
The Node 03 command can itself carry the port:

```text
flash_tool.exe --port {{ser1_port}} --image fat.bin
```
Transfer, using the DUT Bluetooth name as a per-board folder:

```text
Name          Push FAT image
Type          SFTP Push
Local path    D:\images\{{dut_bt_name}}\fat.bin
Remote path   /tmp/fat.bin
```
ExternalGui, showing the expected DUT identity to the operator:

```text
Name          Flash confirmation
Type          External Test GUI
Tool / GUI path  C:\Tools\FlashTool\FlashTool.exe
Prompt        Flash {{dut_bt_name}} ({{dut_bt_addr}}) and click PASS
```
Wi-Fi and Bluetooth rows use the same tokens in the RF JSON. Use the
`Copy {{variable}}` button because `Insert into command` has no target
in the RF editor:

```text
Type          Wi-Fi Scan
RF config     {"mode": "rssi_only", "ssid": "{{ssid}}", "password": "{{password}}"}

Type          Bluetooth RSSI
RF config     {"mode": "rssi_only", "expected_name": "{{bt_name}}"}
```

### Check before you lock

- A Capture-enabled console row names what it expects; a Capture row
  without any judge cannot pass and the save is blocked with that
  reason. A Wait-only / Send-only row is a structure step and ends as
  DONE.
- A row marked `Not test` is published disabled and skipped - it never
  claims a PASS.
- A fail-only capture returns PASS when the unwanted message never
  appears inside the capture timeout.
- A timeout in Wait / Send / Capture is a FAIL, never a PASS.
- Duplicate non-firmware step names are refused. Duplicate firmware
  names are allowed.
- A Console serial / Console SSH / Console message row has a `Channel`.
- Every SFTP / Serial Transfer row has a `Channel`; a multi-file bundle
  carries at least one file.
- A sequence in which every row is `Not test` is refused.

### If the node refuses to lock

- `step name must not be empty` - give the selected step a name.
- `duplicate step names in the sequence` - rename one of the two
  non-firmware steps.
- `step '<name>': Console.cli requires a command` - fill `Command`.
- `step '<name>': ExternalGui.flash requires params.slot in ('fat',
  'oobe')` - choose `fat` or `oobe`, or import the row from Node 03.
- `step '<name>': console ... requires a channel` - select `ser1` /
  `ser2` / `ssh1` … from the Channel combo.
- `step '<name>': capture requires Expect pass / Expect fail` - add
  evidence, or mark the row `Not test` / leave it as a setup row.
- `every FCT row is marked Not test` - enable at least one row.
- A `{{name}}` not shown in `Run variables` is refused. Use only the
  listed tokens or ask Node 04 to provide the value.
