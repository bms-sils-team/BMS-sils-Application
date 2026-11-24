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
  4. dist\bms_sils\licenses: the licence of llvm-mingw, the licence files of Python and of every package of the
     virtual environment, and an index of them (THIRD_PARTY.md, third_party.json). The build stops when a package has
     no licence text (tools\standalone\collect_licenses.py).
  5. dist\bms_sils\NOTICE.md: whose work is in the bundle and under which terms (tools\standalone\NOTICE.md).
  6. With -Zip: dist\bms_sils-<version>-<date>.zip with the folder bms_sils in it, and next to it a .sha256 file with
     the SHA-256 of the zip, for passing the bundle on.

  Then tools\standalone\smoke_standalone.py checks the bundle (with --zip <file> it checks the zip: the hash, and the
  bundle as it comes out of the zip).

.PARAMETER Venv
  The virtual environment.

.PARAMETER Toolchain
  The folder of the llvm-mingw release (default: <parent of the repository>\_toolchains\<folder of toolchain.json>).

.PARAMETER Zip
  Also write the zip of the bundle and its SHA-256.
#>
param(
    [string]$Venv = "",
    [string]$Toolchain = "",
    [switch]$Zip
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
if ($LASTEXITCODE -ne 0) { throw "collecting the licence files failed: a package has no licence text (see the lines above)" }

# the notices of the bundle
Copy-Item (Join-Path $PSScriptRoot "NOTICE.md") (Join-Path $bundle "NOTICE.md")

$size = (Get-ChildItem -Recurse -File $bundle | Measure-Object -Sum Length).Sum
Write-Host ("bundle: {0} ({1:N0} MB)" -f $bundle, ($size / 1MB))

if ($Zip) {
    # one file to pass on, with the folder bms_sils in it, and its SHA-256
    $env:PYTHONPATH = $repo
    $version = (& $py -P -c "import bms_core; print(bms_core.__version__)").Trim()
    if ($LASTEXITCODE -ne 0 -or -not $version) { throw "the version of bms_core could not be read" }
    $zipPath = Join-Path $dist ("bms_sils-{0}-{1}.zip" -f $version, (Get-Date -Format "yyyyMMdd"))
    foreach ($old in @($zipPath, ($zipPath + ".sha256"))) { if (Test-Path $old) { Remove-Item -Force $old } }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::CreateFromDirectory($bundle, $zipPath, [System.IO.Compression.CompressionLevel]::Optimal, $true)
    $hash = (Get-FileHash -Algorithm SHA256 $zipPath).Hash.ToLower()
    [System.IO.File]::WriteAllText($zipPath + ".sha256", ("{0}  {1}`n" -f $hash, (Split-Path $zipPath -Leaf)), (New-Object System.Text.ASCIIEncoding))
    Write-Host ("zip: {0} ({1:N0} MB), sha256 {2}" -f $zipPath, ((Get-Item $zipPath).Length / 1MB), $hash)
}
