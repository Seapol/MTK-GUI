# Station Equipment

> **Where this chapter sits:** the `Help` button on the Equipment page action
> bar opens exactly this chapter - the action bar belongs to the station file,
> not to the block diagram.
> **Read next:** [Equipment Page](05_equipment.md) for the editor itself,
> [Instruments](06_instruments.md) for the five models.

The station - rack instruments, HOST PC network, console channels and their
connection parameters - is described in **one** file:

```
<config_dir>/Station_Equipment_config.yaml
```

`<config_dir>` is the station's writable config folder
(`mtkgui.app_paths.config_dir()`): `MTK_GUI\config` beside the executable in a
package, `<repo>/config` when running from source. It lives here so it is
written and read in one predictable place; the package seed only supplies the
factory template.

The file used to be `work\Station_Equipment_config.yaml`. On the first launch
after the move, a missing `config` file is copied once from the legacy `work`
location; the old file is left in place and never deleted.

The project YAML is the opposite: **per product / project**, and it stores only
an **import snapshot** of the equipment plus the console channel **names** -
never a COM port, IP address or password.

## Edit and save the station in five steps

1. Open the `Equipment` tab and click the block you need to change
   (instrument, `Host PC RJ45 Wired Network`, `Console Configuration`, …).
2. Edit the fields, press `OK` in the window - the page keeps the values.
3. Repeat for every block you touched; nothing is written yet.
4. Press `Apply Save Station Config` on the action bar at the bottom of the
   page (tooltip: `Persist the station hardware into
   Station_Equipment_config.yaml`).
5. Confirm the Event Log line and, next launch, the
   `Station config loaded: <id> @ <host>, N instruments` line.

![The Equipment page action bar - Apply Save Station Config and Help](images/07_station_equipment.png)

`Apply Save Station Config` is the only writer of the station file. It collects
the page configs, the console channels and the current fixture type, then
writes the file atomically. It **never** writes the project YAML.

The single-source rule: **the station owns the ports and credentials; the
project stores the channel names.**

## What the file contains

Five top-level blocks, in this order:

| Block | Contents |
|---|---|
| `schema_version` | schema version, always `1` |
| `station` | `id` (e.g. `STN-DEMO-01`), `host`, `saved_at`, `revision` |
| `equipment` | every Equipment-page block: HOST PC, instruments, fixture, control board, host PC network, router |
| `console` | console channels by name (`SER1`..`SER4`, `SSH1`) with their connection parameters |
| `capabilities` | human-readable snapshot: instruments, resources, fixture type, console names, peripherals |

`capabilities` is a **snapshot, never a write source** - it is recomputed from
`equipment` + `console` + the fixture type on every save and every load.
Hand-editing `equipment` or `console` therefore shows up on the Equipment page
as soon as the file is loaded.

## Startup load

On every launch, before the first paint, the GUI reads the file:

| Situation | What happens |
|---|---|
| **Migrated from the old location** | the `config` file is missing but `work\Station_Equipment_config.yaml` exists: it is copied once, and the Event Log shows `Station config migrated from <legacy> to <new>`; the old file stays |
| **File missing** | a template is built from the factory defaults, saved, and logged as `Station config not found - created at <absolute path>`; the page then has a serial console (`SER1`) ready for its port |
| **File valid** | equipment configs and console ports are applied; the fixture type in the file wins over the login choice; the log shows `Station config loaded: <id> @ <host>, N instruments` |
| **File invalid** | the GUI starts **read-only**: `Station config invalid: <first error>; Equipment is read-only and Run is disabled`; the Equipment page configuration and its save button are disabled, Run is disabled, and the file is not overwritten |

The invalid-file case is the one to recognise: it protects a station from
running on a half-understood configuration. Fix the YAML (or delete it to let
the GUI recreate the template) and restart.

## Instrument availability

Instrument rows are probed with a real VISA `*IDN?` query when the page loads
and when station equipment is refreshed - there is no manual identify button.
The probe covers the three roles `DAQ973A`, `U2355A`, `N5747A` and updates each
row's `Status` from the returned model and serial. Without PyVISA or a VISA
backend the row reports the instrument as not present together with the probe
reason; it never fabricates a connection or a serial number. Only instruments
are probed - peripherals are never queried.

## Relation to the Equipment page

The [Equipment Page](05_equipment.md) is the editor for this file: its
`Apply Save Station Config` button is the only writer, and the startup load is
what fills the page. Wi-Fi, Bluetooth and router values stored here are the same values
the DUT-side scripts read, so a script never carries its own copy of an
SSID or password.
