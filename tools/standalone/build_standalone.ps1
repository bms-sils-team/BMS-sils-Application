<#
.SYNOPSIS
  Build the standalone bundle of BMS SILS: dist\bms_sils\bms_sils.exe, for a Windows PC without MATLAB, MSVC or Python.

.DESCRIPTION
  1. A virtual environment of its own (default <parent of the repository>\_venvs\standalone, from python.org Python
     3.12) with the packages of tools\standalone\requirements-standalone.txt; the user's Python is not changed.
  2. PyInstaller with tools\standalone\bms_sils.spec into dist\bms_sils (work files in build\pyinstaller).
  3. The clang toolchain that tools\standalone\toolchain.json names, copied to dist\bms_sils\toolchain\<folder>
     without the folders of the other targets (aarch64, armv7, i686), its Python, busybox and documents; its
     LICENSE.TXT is copied with it.
  4. dist\bms_sils\licenses: the licence of llvm-mingw and the notes of the bundled Python packages.

  Then tools\standalone\smoke_standalone.py checks the bundle (run it with the same virtual environment).

.PARAMETER Venv
  The virtual environment.

.PARAMETER Toolchain
  The folder of the llvm-mingw release (default: <parent of the repository>\_toolchains\<folder of toolchain.json>).
#>
param(
    [string]$Venv = "",
    [string]$Toolchain = ""
)
$ErrorActionPreference = "Stop"
$repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$parent = Split-Path $repo -Parent
if (-not $Venv) { $Venv = Join-Path $parent "_venvs\standalone" }
$py = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Host "virtual environment $Venv"
    & py -3.12 -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw "py -3.12 -m venv $Venv failed" }
}
& $py -m pip install --disable-pip-version-check -q -r (Join-Path $PSScriptRoot "requirements-standalone.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install of requirements-standalone.txt failed" }

$dist = Join-Path $repo "dist"
& $py -m PyInstaller --noconfirm --clean --log-level WARN --distpath $dist --workpath (Join-Path $repo "build\pyinstaller") (Join-Path $PSScriptRoot "bms_sils.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
$bundle = Join-Path $dist "bms_sils"

# the toolchain, x86_64 only
$info = Get-Content (Join-Path $PSScriptRoot "toolchain.json") -Raw | ConvertFrom-Json
if (-not $Toolchain) { $Toolchain = Join-Path $parent ("_toolchains\" + $info.folder) }
if (-not (Test-Path (Join-Path $Toolchain "bin\clang.exe"))) { throw "clang of llvm-mingw not found in $Toolchain" }
$target = Join-Path $bundle ("toolchain\" + $info.folder)
if (Test-Path $target) { Remove-Item -Recurse -Force $target }
$skip = @("aarch64-w64-mingw32", "armv7-w64-mingw32", "i686-w64-mingw32", "arm64ec-w64-mingw32", "python", "busybox", "share") |
    ForEach-Object { Join-Path $Toolchain $_ }
robocopy $Toolchain $target /E /NFL /NDL /NJH /NJS /NP /XD $skip | Out-Null
if ($LASTEXITCODE -ge 8) { throw "copying the toolchain failed (robocopy $LASTEXITCODE)" }
$global:LASTEXITCODE = 0

# licences
$lic = Join-Path $bundle "licenses"
New-Item -ItemType Directory -Force $lic | Out-Null
Copy-Item (Join-Path $Toolchain "LICENSE.TXT") (Join-Path $lic "llvm-mingw-LICENSE.TXT")
& $py (Join-Path $PSScriptRoot "collect_licenses.py") $lic
if ($LASTEXITCODE -ne 0) { throw "collecting the licence files failed" }

$size = (Get-ChildItem -Recurse -File $bundle | Measure-Object -Sum Length).Sum
Write-Host ("bundle: {0} ({1:N0} MB)" -f $bundle, ($size / 1MB))
