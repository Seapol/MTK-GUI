# iperf3 for MTK GUI

Host-side throughput server used by FCT Wi-Fi / iPerf test rows. The DUT is
always the iperf3 **client**; MTK starts or reuses the **server** on the host.

## Which platform uses what

| Platform | Binary used | How MTK finds it | Station setup |
|---|---|---|---|
| Windows x64 | `iperf3.exe` + `cygwin1.dll` in this folder | bundled copy first (`_internal/tools/iperf3/`), then `PATH`, then WinGet | none |
| macOS | system `iperf3` (no `.exe`) | `PATH` (`/opt/homebrew/bin` or `/usr/local/bin`) | `brew install iperf3` |

The files in this folder are **Windows-only**. Do not copy `iperf3.exe` or
`cygwin1.dll` to a Mac; macOS uses its native build.

## When it is used

- A Wi-Fi throughput row is enabled in the FCT plan.
- The DUT has an IP address and can reach the host IP configured in the plan
  (for FRDM-IMX93 this is normally `192.168.71.8`).
- MTK starts `iperf3 -s -p 5201` before the row if no healthy listener exists,
  reuses an already-listening process, and stops the one it started on exit.

Manual check on the host:

```bash
iperf3 -s -p 5201
# on the DUT:
iperf3 -c <host_ip> -p 5201 -t 10
```

## Basic rules

1. Windows station: install nothing; keep the whole `tools/iperf3/` folder
   together when rebuilding the package.
2. macOS station: install iperf3 with Homebrew and confirm `which iperf3`
   resolves; no bundled binary is used on macOS.
3. Allow inbound TCP 5201 through the host firewall. A blocked port looks like
   `iperf server unavailable`, not a DUT failure.
4. To test another Windows build without repackaging, set
   `MTKGUI_IPERF3=C:\path\to\iperf3.exe`. This override is only read on Windows.
5. `iperf3.exe` and `cygwin1.dll` are one build; replace or upgrade them
   together. Never mix versions.
6. If the binary is missing, the row reports ERROR `iperf server unavailable`.
   It is an infrastructure error and must not be judged as DUT FAIL.

## Files and provenance

| File | Version / SHA256 |
|---|---|
| `iperf3.exe` | iperf 3.22.1 — `5b41d8bcf410bcfbb1189806fac6983118ba047f5149d6dbf423ff86ab591f1e` |
| `cygwin1.dll` | Cygwin runtime from the same build — `ed9d5379061e5de79c3375cc62246c2142ea1c97d94f4d16bfbea6fb1b7fc889` |

Source: <https://github.com/ar51an/iperf3-win-builds/releases/tag/3.22.1>
(`iperf-3.22.1-win64.zip`). Upstream: <https://github.com/esnet/iperf>.

Licenses: `LICENSE-iperf3.txt` (BSD-3-Clause) and `LICENSE-cygwin.txt`
(GPL-2.0). Keep both files beside the binaries when redistributing.
