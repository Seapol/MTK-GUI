# Bundled iperf3 (Windows)

MTK GUI starts a host-side `iperf3 -s` itself; the Windows deployment must
not depend on a separately installed copy.  This folder is packaged into
`_internal/tools/iperf3/` and `mtkgui/engine/iperf_server.py` looks here
first, then falls back to `PATH` and the WinGet package tree.

| File | Version / hash |
|---|---|
| `iperf3.exe` | iperf 3.22.1, SHA256 `5b41d8bcf410bcfbb1189806fac6983118ba047f5149d6dbf423ff86ab591f1e` |
| `cygwin1.dll` | Cygwin runtime shipped by the same build, SHA256 `ed9d5379061e5de79c3375cc62246c2142ea1c97d94f4d16bfbea6fb1b7fc889` |

Source: <https://github.com/ar51an/iperf3-win-builds/releases/tag/3.22.1>
(`iperf-3.22.1-win64.zip`).  Upstream iperf3: <https://github.com/esnet/iperf>.

Licenses: `LICENSE-iperf3.txt` (BSD-3-Clause) and `LICENSE-cygwin.txt`
(GPL-2.0; the Cygwin runtime is redistributed unmodified with its binary).
Keep both files next to the binaries when the package is rebuilt.

Do not replace one file alone: `iperf3.exe` and `cygwin1.dll` come from the
same build and are upgraded together.
