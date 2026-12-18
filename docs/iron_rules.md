# Iron Rules (machine-checked)

These rules are enforced by `tools/rules_gate.py`. A build must run it
before packaging; a non-zero exit blocks the build.

1. **Mac authors code, Windows only verifies.** No source edit is made on
   the Windows deployment host; Windows receives a built artifact.
2. **No Python source in a deployment directory.** `dist/`, `build/` and
   any `C:\mtk` deployment tree contain executables / data only. A `.py`
   file there is a leak and must be deleted.
   Exception: the shipped demo tree `dist\<bundle>\examples\` (copied
   verbatim from the repository's `examples/` by `build_windows.ps1`)
   may contain its own helper scripts such as `scripts/bt_adv.py` - it
   is demo data, not bundle source, and the gate skips it.
3. **No temporary one-off scripts in the repository root.** Names such as
   `tmp_*.py`, `debug_*.py`, `fix_*.py`, `scratch_*.py` are rejected; put
   reusable tools under `tools/` and tests under `tests/`.
4. **Runtime dependencies ship with the exe.** Hardware / credential
   libraries (PyVISA, keyring) are declared in `requirements.txt` and in
   the PyInstaller specs. The frozen exe never installs at run time.
5. **One release version.** `mtkgui.__version__` is the only version
   source; release notes and the Help page read it.
6. **Reboot is out-of-band only.** A reboot is never a YAML test step.
7. **FAIL = DUT, ERROR = station.** A platform / instrument / credential
   problem is ERROR, never a DUT FAIL.

Run:

```bash
python tools/rules_gate.py
```
