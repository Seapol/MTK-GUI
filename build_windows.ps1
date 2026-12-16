# build_windows.ps1 - one-shot Windows package build for MTK_GUI.
#
# Usage:
#   .\build_windows.ps1                          # default: dist\MTK_GUI\
#   .\build_windows.ps1 -OutDir D:\release\v1.9  # package anywhere
#   .\build_windows.ps1 -KeepRunning             # don't stop a running GUI
#
# Notes:
#   * Any running MTK_GUI.exe is force-stopped first so PyInstaller can
#     replace the locked onedir bundle (permission error otherwise).
#   * v2/C3: no project data ships in the package any more.  ``_internal\
#     config`` carries the FACTORY DEFAULTS only; the first launch seeds
#     the writable ``config\`` folder beside the exe.
#   * -OutDir accepts a relative or absolute path; the exe lands at
#     <OutDir>\MTK_GUI\MTK_GUI.exe.

param(
    [string]$OutDir = "dist",
    [switch]$KeepRunning
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

# Iron rules are a blocking build gate (docs/iron_rules.md).
python "$root\tools\rules_gate.py"
if ($LASTEXITCODE -ne 0) {
    throw "Iron rules gate failed - build stopped."
}

if (-not $KeepRunning) {
    Get-Process -Name "MTK_GUI" -ErrorAction SilentlyContinue |
        Stop-Process -Force
    Start-Sleep -Seconds 2
}

$distAbs = [System.IO.Path]::GetFullPath(
    [System.IO.Path]::Combine($root, $OutDir))
$workAbs = [System.IO.Path]::Combine($root, ".build_tmp")

Write-Host "==> dist path : $distAbs"
Write-Host "==> config    : factory defaults in _internal\config (seeded on first launch)"

Push-Location $root
try {
    # PyInstaller logs INFO to stderr; pwsh 7 turns native stderr into
    # an error record that aborts under $ErrorActionPreference=Stop,
    # so lower the preference for the build call only.
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $buildLog = & ".venv\Scripts\pyinstaller.exe" `
            --clean --noconfirm `
            --distpath $distAbs `
            --workpath $workAbs `
            MTK_GUI_windows.spec 2>&1
        $buildExit = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevEap
    }
    $buildLog | Select-Object -Last 6 | Out-Host
    if ($buildExit -ne 0) {
        throw "pyinstaller failed (exit $buildExit)"
    }
}
finally {
    Pop-Location
}

$exe = Join-Path $distAbs "MTK_GUI\MTK_GUI.exe"
if (Test-Path -LiteralPath $exe) {
    $file = Get-Item -LiteralPath $exe
    $internal = Join-Path $distAbs "MTK_GUI\_internal"
    # v2/C3: _internal\config must carry the four factory seeds and
    # _internal\projects must NOT exist any more
    $configDir = Join-Path $internal "config"
    $configOk = (Test-Path -LiteralPath (Join-Path $configDir "permissions.json")) -and
        (Test-Path -LiteralPath (Join-Path $configDir "settings.json")) -and
        (Test-Path -LiteralPath (Join-Path $configDir "report_paths.json")) -and
        (Test-Path -LiteralPath (Join-Path $configDir "rules\base.v2.json"))
    $projOk = Test-Path -LiteralPath (Join-Path $internal "projects")
    # M46: the project-assets template must reach _internal\assets
    $assetsDir = Join-Path $internal "assets"
    $assetsOk = Test-Path -LiteralPath $assetsDir
    $sizeTxt = "{0:N0} bytes ({1:N1} MB)" -f $file.Length, ($file.Length / 1MB)
    Write-Host "==> OK: $exe"
    Write-Host "    size    : $sizeTxt"
    Write-Host "    config seeds     : $configOk"
    Write-Host "    assets template  : $assetsOk"
    if (-not $configOk) {
        Write-Host "==> ERROR: _internal\config is missing a factory seed"
        exit 1
    }
    if ($projOk) {
        Write-Host "==> ERROR: _internal\projects must not ship (runtime data only)"
        exit 1
    }
    if ($assetsOk) {
        $af = (Get-ChildItem -LiteralPath $assetsDir -Recurse -File |
            Measure-Object).Count
        Write-Host "    assets files     : $af"
    }

    # Examples (2026-12-15): the two tracked plans must reach the station
    # BESIDE the exe, never inside _internal - a fresh station has to be able
    # to press Run before it owns a project.  Runtime droppings a dev machine
    # may have left in the tree are filtered out; sample_output/ is source
    # (the shipped certificates / MES CSVs / event logs) and stays.
    $examplesSrc = Join-Path $root "examples"
    $examplesDst = Join-Path $distAbs "MTK_GUI\examples"
    if (-not (Test-Path -LiteralPath $examplesSrc)) {
        Write-Host "==> ERROR: examples folder not found at $examplesSrc"
        exit 1
    }
    if (Test-Path -LiteralPath $examplesDst) {
        Remove-Item -LiteralPath $examplesDst -Recurse -Force
    }
    Copy-Item -LiteralPath $examplesSrc -Destination $examplesDst -Recurse -Force
    Get-ChildItem -LiteralPath $examplesDst -Recurse -Directory `
        -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -eq "__pycache__" } |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Get-ChildItem -LiteralPath $examplesDst -Recurse -File `
        -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -eq "fat_result.json" -or $_.Name -eq "fat.log" } |
        Remove-Item -Force -ErrorAction SilentlyContinue

    $exIct = Join-Path $examplesDst "ict_96624\S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml"
    $exFct = Join-Path $examplesDst `
        "fct_frdm_imx93\FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml"
    $exCount = (Get-ChildItem -LiteralPath $examplesDst -Recurse -File |
        Measure-Object).Count
    Write-Host "    examples         : $exCount files beside the exe"
    $exDesign = @("design_files\96317", "design_files\97122")
    if (-not ((Test-Path -LiteralPath $exIct) -and
              (Test-Path -LiteralPath $exFct))) {
        Write-Host "==> ERROR: examples\ is missing one of the two shipped plans"
        exit 1
    }
    foreach ($rel in $exDesign) {
        if (-not (Test-Path -LiteralPath (Join-Path $examplesDst $rel))) {
            Write-Host "==> ERROR: examples\$rel is missing"
            exit 1
        }
    }
} else {
    Write-Host "==> ERROR: exe not found at $exe"
    exit 1
}
