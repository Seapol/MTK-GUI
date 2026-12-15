## 03 · Firmware Config

> Node 03 of the seven-node [Yaml Build](../09_yaml_build.md) wizard. Previous: [02 Parse nets for ICT](02_parse_nets.md). Next: [04 Station Resources](04_station_resource.md).

This node builds a list of **firmware flash items**. It only configures;
node 06 places the items in the FCT sequence and the FCT run executes them.

![Node 03 panel - one flash item on the CLI branch](images/steps_03_firmware.png)

### Before you start

- Have the flash method ready: a `CLI command` with its working directory,
  or a third-party `Flash GUI` executable.
- Decide the operations this project needs: FAT, OOBE, MCUlink, a
  debug-probe firmware update, or any other update.
- Know the exact pass and fail strings the tool prints. The keyword
  dropdown offers `PASS`, `COMPLETE`, `COMPLETED`, `SUCCESSFUL`, `100%`
  for pass and `FAIL`, `ERROR`, `EXCEPTION`, `TIMEOUT` for fail; the last
  item is `Customized…` for a project-specific string.

### Steps

1. Fill the right-side template: `Name`, then choose `CLI command` or
   `Flash GUI` (the other block greys out).
2. CLI: set `Terminal`, `Run as admin`, `Show terminal`,
   `Working Directory` + `Browse…`, `Command`, `Pass keyword`,
   `Fail keyword`, `CLI idle timeout`.
3. GUI: set `Working Directory` + `Browse…`, `Tool path` + `Browse…`,
   `Arguments`. There is no timeout field for the third-party GUI.
4. Optionally fill `Operator message · Go / Stop`. Empty = automatic;
   non-empty = the operator must click `Go` before the flash.
5. Press `Add to list`; the item appears on the left and the template
   clears for the next entry.
6. Repeat for every flash operation, then `Lock & Next →`.
The left list order is node 06's default insertion order. Right-click an
item for `Edit`, `Duplicate`, `Delete`.

### Example - CLI

```text
Name              FAT image
Method            CLI command
Working Directory C:\MTK\frdm-imx93\flash
Command           flash_tool.exe --image fat.bin
Pass keyword      PASS
Fail keyword      FAIL
CLI idle timeout  60
```

### Example - Flash GUI

```text
Name              OOBE image
Method            Flash GUI
Working Directory C:\MTK\frdm-imx93\oobe
Tool path         C:\MTK\frdm-imx93\oobe\flash_gui.exe
Arguments         --image oobe.bin
Operator message  Connect the DUT, then press Go.
```

### CLI idle timeout

The timeout is an **output-idle** timeout, never a total run time:
- The command starts; every stdout / stderr character resets the clock.
- Consecutive `CLI idle timeout` seconds with no new character is FAIL,
  and the CLI process is killed.
- A command that keeps printing never times out.
- Default 60 s; editable per item (1–86400 s).
- A pass keyword seen before the idle timeout does not rescue the step:
  the timeout verdict still wins.
The same rule is used by node 03 `Test this step` and by a formal FCT
run (node 06). The third-party GUI has no timeout at all: MTK waits
until the operator clicks `PASS` / `FAIL`.

### Test this step

- CLI: runs `Command` in `Working Directory`; the pass keyword found =
  PASS, not found = FAIL. The idle timeout above also applies.
- GUI: only checks that the third-party GUI starts; start = PASS, failure
  = FAIL. It does not wait for a full flash. A formal FCT run waits
  until the operator answers `PASS` / `FAIL` after the flash.
- A non-empty `Operator message` must open its Go / Stop box in both
  methods.
- Test output stays in `View log` and never enters the DUT report; only a
  formal FCT run writes CLI logs to the report.

### Check before you lock

- One item = one flash row in node 06. No separate `Message.gostop` row
  is generated.
- A Test failure is advisory: the item can still be added, but it may not
  run in FCT.
- No items is legal: FCT then runs without flashing.
