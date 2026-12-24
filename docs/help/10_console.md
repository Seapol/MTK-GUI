# Console

> **Where this chapter sits:** the `Console` popup opened by the `Console`
> button inside the `FCT` tab of [Test Work Flow](04_test_workflow.md). The
> pane's own **Help** button opens this chapter.
> **Read next:** [22. FCT Step Types](ref/22_fct_step_types.md) for the console step
> family (`Console`) and the console message dialogs (`Message`).

Five fixed serial / SSH terminals, a Linux command helper and pop-out windows.
FCT console rows read the same channel buffers to judge what the DUT said.

![Console pane: Auto open/close Selected port checkbox, SER1 selected, port row, Config / Open / Close / Float, Annotate / Record / Cmd Helper action row, log and Send row](images/12_console.png)

## Open a serial channel in five steps

1. Plug the DUT UART in, open the `SER1` tab and pick the port in its `Port:`
   dropdown. If the list is empty press `Refresh` next to it - every SER tab
   shares one enumeration.
2. Click `Open`. In Real mode an unconfigured endpoint opens the Equipment
   Console Config instead of connecting; fix it there and reopen.
3. Wait for `Connected COMx @ 115200` in the log, then type in the send row and
   press `Enter` (or `Send`). `CR+LF` is on by default - switch to `LF only` for
   a Linux / Yocto shell.
4. Read the log: RX is shown exactly as the DUT sent it (ANSI colours
   restored, `error` lines red, `warn` orange), your TX is echoed in cyan.
5. `Float` the channel when you want it in its own window - closing that window
   only hides it and RX keeps arriving.

For an SSH channel the same flow applies to `SSH1`, except that the endpoint
(`DUT Host`, `Port`, `Username`, `Password`) is configured once in Equipment >
Host PC and the password lives in the OS keyring.

## Channels

- The panel has **five fixed tabs**: `SER1` ... `SER4` and `SSH1`.
  Tabs always exist; an unconfigured tab stays visible and tells the
  operator to open `Config`.
- Per-channel accent colors identify the channels at a glance:
  `SER1` green, `SER2` yellow, `SER3` orange, `SER4` red, `SSH1` blue.
- **Help** in the pane header opens this page. It renders in the background
  and shows an inline progress bar only when rendering takes longer than
  300 ms; the button stays disabled for the duration of the render.
- Each tab header carries four actions:
  - **Config** - jumps to Equipment > Host PC > serial / ssh and opens
    the matching Console Config dialog. Saving there updates the tab
    immediately.
  - **Open** / **Close** - connect / disconnect the channel. They are
    mutually exclusive: `Close` is grey while offline, `Open` is grey
    while online.
  - **Float** - pops the channel out into its own console window; dock
    it back from that window.
- **Equipment > Host PC** is the single source of channel parameters
  (ports, baud, host, user). The project YAML `console` section only
  selects which of the five tabs are auto-connected before FCT; it
  never creates or deletes tabs.
- Loading a project keeps all five tabs; only the remembered
  auto-connect set changes. Closing the project clears logs and
  disconnects, but keeps the five tabs.

## Connection Parameters

`Config` on a tab (or the matching group in Equipment) opens ONE
`Console Configuration` dialog:

- **SER1...SER4** (2x2 grid): every field is an editable dropdown -
  `Baud` (default 115200), `Data bits` (8), `Parity` (None),
  `Stop bits` (1), `Flow control`. There is **no Port field** here.
- **SSH1** (two compact rows): `DUT Host` and `Port` (default 22) on
  the first row, `Username` and `Password` on the second. The host is
  the DUT's SSH server, not the Host PC test controller. A fresh
  station shows the FRDM-IMX93 example `192.168.1.100 / root`; all
  fields stay editable. The password starts blank, has an eye button
  to show/hide it, and is stored in the OS keyring, not in YAML. A
  saved station keeps its own host / user; a blank password there
  means the keyring already holds it.
- Changes while a channel is online are applied on the next `Open`.

### Runtime COM Port

A serial COM port is runtime state, not configuration:

- Each SER tab header has a `Port:` dropdown. It lists the COM ports
  enumerated on this PC at that moment; it is never written to the
  station file or the project YAML.
- Each SER tab has a `Refresh` button immediately right of its
  `Port:` dropdown. One click enumerates the host once and all four
  SER tabs share the result. Opening any `Port:` dropdown also
  re-enumerates.
- A port already opened by this MTK process is removed from all four
  dropdowns. The owning tab shows it as read-only `COMx (open)` in
  place of its dropdown, so the connection stays visible without the
  port becoming selectable again. `Refresh` never opens / closes /
  resets a port and never steals a port from another application. A
  port owned by another program still appears; `Open` then reports the
  OS error in a dialog and the GUI stays alive.
- If a project needs a SER channel and no runtime port is selected, the
  run is blocked as **ERROR** (station configuration, not a DUT FAIL)
  with `Go to Console`; it never silently falls back to COM1.

### Auto open/close Selected port

The console header has one checkbox, **Auto open/close Selected port**. It is
off by default and its state is remembered across restarts.

1. Tick the checkbox once and pick the COM port for each SER channel used by
   the plan (for example `COM5` for `SER1`). The selected port is remembered
   with the workstation settings, so it does not need to be chosen again
   after restarting MTK.
2. Press **Run**. MTK opens the remembered selected port before the first
   FCT step and logs the connection in the channel log.
3. When the run ends, MTK saves logs and reports first, then closes the
   selected port automatically and prints `Auto-closed COMx after run - swap
   the DUT board, then press Run to reopen it.` Unplug the finished board,
   connect the next one and press **Run** again; the same port is reopened
   without opening the Console pane.
4. If the remembered COM number is no longer present when **Run** is pressed
   (for example the USB-serial adapter re-enumerated as another COM number),
   the run does not start. MTK shows **Selected COM Port Not Available**
   with **Go to Console** and **Cancel**. Choose **Go to Console**, pick the
   correct COM port in the `Port:` dropdown, then press **Run** again.


### Open / Close Behavior

- `Open` copies the configured parameters into the channel before
  starting the worker.
- In Real mode the endpoint must be configured: with no serial port
  (or no DUT Host), the Equipment Console Config opens automatically
  and the channel is not opened until a valid endpoint exists.
- The connection runs in a background worker thread; the console log
  shows `Connected <port> @ <baud>` (serial) or
  `Connected <user>@<host>:<port>` (SSH) and later
  `Channel disconnected`.
- **Virtual mode** needs no hardware: serial channels open a simulated
  DUT (boot log, shell prompt, rule-based command replies), SSH shows
  a simulated connection banner.
- `Close` stops the worker; the log content is kept.

## Linux Command Helper

The `Cmd Helper` button in the console action row opens a **non-modal**
Linux command palette. The console stays interactive while the palette
is open: you can type in the Send line, open a port, or switch tabs.

- The top row keeps the `All` / `Diagnostics` / `Control` group filter
  and a search box.
- `Diagnostics` commands are read-only (system / kernel / network /
  USB / PCI inspection) and only fill the Send line.
- `Control` commands are reversible changes (link up/down, service
  restart, cache drop). They ask for confirmation before filling the
  Send line; they never send by themselves.
- The palette shows the matching command chips and its own `Close`
  button. It remembers its size between opens.
- Formatting, erase, reboot and flash commands are deliberately not in
  the library.

## Console Log Area

The full console widget lives in the pop-out window (below); its log
area offers:

- `Timestamp` - prefix every line with `[HH:MM:SS.mmm]` (default
  **off**; the raw stream is shown untagged, like Tera Term).
- `HEX` - render incoming bytes as hex pairs instead of text.
- `Auto scroll` - keep the view at the newest line (default on).
- `Filter...` - only **incoming** lines containing this text
  (case-insensitive) are appended; the already-rendered history stays
  untouched.
- `Annotate` / `Record` - capture the session as draft FCT steps.
- `Cmd Helper` - open the non-modal Linux command palette.
- `Clear` - wipe the log view.
- `Save` - write the log to a `.txt` file; the suggested name is the
  channel default plus a timestamp, e.g. `ser1_log_20260110_120000.txt`.
- The view keeps the newest **5000 lines** per channel; older lines are
  dropped in batches so a full production shift stays responsive and
  memory-flat. The DUT report appendix is unaffected - it is built from
  the run's own receive buffer, not from this view. Use `Save` when a
  complete transcript must be kept.
- Received data is parsed for ANSI color sequences and rendered with
  the original colors restored (Tera Term style); lines containing
  `error` are highlighted red and bold, lines with `warn` /
  `warning` orange.
- Lines are **not** prefixed with any `RX>>` / `TX>>` / `SYS>>` tag -
  the RX stream is shown exactly as the DUT sent it. A lone carriage
  return inside the stream refreshes the last line in place, so DUT
  progress bars (e.g. `... 42%`) animate on one line instead of
  printing a new line per step; redundant blank lines are collapsed.

## Pop-out Console Window

Click `Float` on a tab header (or reuse the window) to pop out the
dedicated per-channel window (minimum size 760 x 480). It hosts the
console log area, the action row and a send panel.

- **Closing the window only hides it** - the console keeps receiving
  data in the background, so a hidden channel never loses RX bytes.
- Window geometry, log font (`Font...` button) and background color
  are remembered per channel and restored on the next open.
- The console background is adjustable in the `View` menu and applies
  to every channel (default black).

## Sending Data

The send panel at the bottom of the pop-out window sends on that
channel:

- Type a command and press `Enter`, or click `Send`.
- `CR+LF` (default on) appends a carriage return + line feed.
- `LF only` appends a bare line feed (`\n`) - the correct ending for a
  Linux / Yocto DUT shell. `CR+LF` and `LF only` are mutually exclusive;
  with both off the payload is sent without any line ending.
- `HEX` sends raw bytes instead of text; use a format such as
  `41 54 0D 0A` (spaces, commas, `0x` prefixes and newlines are
  ignored). Invalid hex input shows a warning and nothing is sent.
- The transmitted line is echoed into the log in **cyan** (no
  `TX>>` tag) and pushed to the send history.
- Sending on a disconnected channel logs
  `Channel not connected; data not sent.`

**Warning:** the `HEX` checkbox of the send panel and the `HEX`
checkbox of the log area are independent - one controls what is sent,
the other how received data is displayed.

## Capture FCT Steps from the Console

The console turns an observed session into draft FCT steps. Nothing is
written to the project YAML until node 07 applies the sequence.

- Tick **Annotate** or **Record** (one mode at a time). The header
  shows the active hint; **Generate has no toolbar button** - it lives
  in the console log's right-click menu.
- Right-click a selection -> **Mark**:
  - TX -> `Command (full TX line)`
  - RX -> `Expected PASS (RX selection)` /
    `Expected FAIL (RX selection)` / `Yes/No interaction`
  - A TX selection always expands to the complete command line, even
    when the drag covered only part of it. A TX/RX mixed selection or
    a selection spanning two TX/RX blocks is rejected - mark one block
    at a time. An RX keyword may be a substring of one RX block.
- **Annotate** / `Generate 1 step` combines this console's annotations
  into ONE step (TX commands are newline-joined).
- **Record** / `Generate N steps` cuts at every TX: each command
  becomes its own step, and the RX after it (PASS / FAIL keywords)
  stays attached to that step. A leading RX starts a listen-only step;
  a Yes/No interaction becomes an operator-confirm boundary.
- Auto Yes/No detection is disabled. A boot-log `[Y/N]` prompt does
  not become a Confirm step unless the operator marks it with
  `Yes/No interaction`.
- Every Generate call creates one **capture batch**. Open Yaml Build ->
  node 06 -> **Import from Console capture** to preview batches:
  - `Selection` shows `full_tx` / `full_rx` / `partial_rx` /
    `interaction`; invalid mixed selections never reach this dialog.
  - Tick only the batches wanted; unticked batches stay in the buffer.
  - Position: `Append to end` (default) or
    `Insert after selected step`.
- Capture batches belong to the current project. Loading or closing
  another project clears the buffer, so a step can never leak into the
  wrong product YAML.

A generated set is a DRAFT, not a verified test: check every row's
channel and keyword before saving. A multi-TX session should use
**Record**, not **Annotate**, or all commands collapse into one step.

## FCT Message Tests and the Channel Buffer

Every channel accumulates all received bytes in an internal read
buffer. The FCT console methods use it as follows:

- **Before the FCT stage** the run auto-connects the console channels
  defined by the project YAML (fallback: every channel with a
  configured endpoint) that are still offline. The phase hint shows
  `Connecting console...` (10 s timeout). If any channel cannot be
  connected, an error popup appears, the run stops and the Overall
  Result becomes FAIL.
- `Console.serial` / `Console.ssh` - the row's `Send` field is written
  as a command line; `Wait for` polls the channel read buffer for the
  keyword(s) (any match passes), and `Expect pass` / `Expect fail`
  search the **whole accumulated buffer** (the boot log may already
  contain the expected keyword). On timeout: no reply at all -> `Error`,
  a reply without the expected keyword -> `FAIL`.
- `Message.ok_console` / `Message.yesno_console` /
  `Message.gostop_console` - console operator dialogs: first wait for
  the expected message on the channel (same wait semantics as a
  `Console.serial` wait), then prompt the operator. `ok_console` shows a
  non-modal OK notice and writes nothing; `yesno_console` sends `y` /
  `n` and always continues; `gostop_console` sends `y` (continue) or `n`
  (stop the run) and its timeout is judged FAIL. The expected message
  comes from the row's `Wait for` field; an empty expected message skips
  the wait and prompts straight away.
- `Console.cli` - the same write / wait / capture behaviour for
  Host-PC command-line steps.
- Keywords are parsed from quoted segments (`'Pass'` or `"OK"`) of the
  step name; without quotes the text after the last comma (minus the
  `(expected)` marker) is used.
- The step `Timeout` (ms) from the FCT editor bounds the wait
  (default 5000 ms).
- Steps published from the Yaml Build (FCT sequence) run through the
  FCT executor: writes go through the channel transport, reads consume
  the console read buffer. Complete lines are returned once, and a
  trailing partial line (a prompt such as `root@imx93frdm:~#`) is
  re-offered on every read so keyword judges can match prompts.
- Judgement follows the **negative-wins** rule: any `Fail` / `Error`
  keyword beats a later `Pass` in the same captured batch.
- Console steps judge with their own keyword / regex tables from the
  step configuration - the global pass / fail keyword tables are not
  applied to raw DUT output (a boot log contains words like `timeout`
  or `error`, which would cause false negatives).
- In Virtual mode these methods run for real against the simulated
  DUT behind the virtual serial channel.

**Note:** while an FCT console step is pending, the row shows
`Running` in the FCT table and the verdict lands in `Result` together
with the elapsed `Duration (s)`.

## Where the text goes

Raw RX / TX traffic stays in the per-channel console log and is **never**
duplicated into the Event Log. Only the events land there: connect /
disconnect, FCT verdicts such as `FCT <step>: found 'Pass' -> PASS`, and
run-control messages, all stamped `YYYY-MM-DD HH:MM:SS` ([Getting
Started](02_getting_started.md#4-event-log)). The status bar carries no console
lights - each tab shows its own state through the `Open` / `Close` toggle and
its log.

## Permissions

- `Open` / `Close` (connect / disconnect) and viewing the console /
  pop-out window stay available for every role.
- The five tabs are fixed; there is no Add / Remove action.
- Changing parameters through **Config** requires `edit_serial_params`;
  without it the dialog shows
  `Operator account cannot change channel parameters.`

## Common Errors and Recovery

- **No ports in the dropdown** - click `Refresh` beside the `Port:`
  dropdown, or reconnect the USB-serial adapter.
- **Channel opens but no data** - check baud rate, `CR+LF` flag and
  that the DUT is powered; try the `HEX` log view to see raw bytes.
- **Garbled text** - mismatched baud rate is the usual cause.
- **FCT step ends Error** - the DUT produced no reply at all before
  the timeout (channel closed or DUT silent); **FAIL** means output
  arrived but the expected keyword did not.
- **Pre-FCT connect fails** - verify cable, port name and parameters;
  channels connected manually beforehand are skipped by the
  auto-connect, so opening them before pressing Run is a valid
  workaround.
