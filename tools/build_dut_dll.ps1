<#
.SYNOPSIS
  Build the example DUT DLLs for the Tier A tick-level harness and record provenance.

  Targets (all built by default):
    v1        dut/Core (unchanged example DUT)            -> build/dut/bms_protection.dll + unit-test exe (run)
    v2        dut/examples/protection_v2 (native v2 DUT)  -> build/dut_v2/bms_dut_v2.dll
    v1_as_v2  dut/Core wrapped by dut/adapters/v1_to_v2.c -> build/dut_v1_as_v2/bms_dut_v2.dll
    afe_host_i2c      dut/examples/afe_host_i2c (AFE IC + host MCU, descriptor dut/dut_afe_host_i2c_example.json)
                      -> build/dut_afe_host_i2c/bms_dut_v2.dll
    gauge_host_smbus  dut/examples/gauge_host_smbus (gauge IC + host MCU, descriptor
                      dut/dut_gauge_host_smbus_example.json) -> build/dut_gauge_host_smbus/bms_dut_v2.dll
  The two host examples take their sources and include folders from their descriptors, and the builder writes their
  .def with the optional entries their sources define (reset, telemetry, command, report).

  Every target is built by bms_core/dut_build.py, the same rules every team DUT build uses:
    - the previous DLL (.lib, .exp) and build_record.json are deleted first, so a failed build never
      leaves an old DLL behind;
    - every source is compiled with cl /W4 /WX /TC <Flags> and the target's interface header force-included
      (/FI), so an entry whose signature differs from the header fails the build (interface_failed);
    - the DLL is linked with the target's .def and /Brepro (same sources and flags give the same SHA-256)
      and must export the entry;
    - build_record.json is always written, with the status ok / build_failed / interface_failed /
      toolchain_missing, compiler, flags and the SHA-256 of every source, header, the .def and the DLL.
  MSVC x64 is found with vswhere: Visual Studio 2022 (any edition or the Build Tools) with the C++ x64
  tools, else a newer one with those tools; the environment variable BMS_VCVARS64 (full path of
  vcvars64.bat) overrides the search.

.PARAMETER Targets  Subset of v1, v2, v1_as_v2, afe_host_i2c, gauge_host_smbus (default: all). A comma list in one argument also works.
.PARAMETER Flags    Optimisation flags (default: /O2 /fp:precise). Use '/fp:fast' only for the documented
                    negative experiment. Warning, language and output flags are fixed by the build rules.
.PARAMETER OutRoot  Output root folder (default: <repo>\build); each target writes into its own subfolder.
.PARAMETER Python   Python 3.12 executable that runs bms_core.dut_build (default: $env:BMS_PYTHON, else
                    'py -3.12', else 'python'). Only the standard library is needed.

  Exit code: 0 = every target built (and the v1 unit test passed); 1 = the v1 unit test failed;
  2 = usage error; 3 = a build or interface check failed, or MSVC or Python is missing (see the target's
  build_record.json and build.log).
#>
param(
    [string[]]$Targets = @('v1', 'v2', 'v1_as_v2', 'afe_host_i2c', 'gauge_host_smbus'),
    [string]$Flags = '/O2 /fp:precise',
    [string]$OutRoot = '',
    [string]$Python = ''
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not $OutRoot) { $OutRoot = Join-Path $repo 'build' }

$spec = [ordered]@{
    v1 = @{
        out = 'dut'; name = 'bms_protection'; entry = 'bms_protection_caller_step'
        def = 'tools\bms_protection.def'; header = 'dut\Core\Inc\bms_protection.h'
        sources = @('dut\Core\Src\bms_protection.c'); includes = @('dut\Core\Inc')
        test = 'tests\unit\test_bms_protection.c'; testExe = 'bms_protection_tests.exe'
    }
    v2 = @{
        out = 'dut_v2'; name = 'bms_dut_v2'; entry = 'bms_dut_step_v2'
        def = 'tools\bms_dut_v2.def'; header = 'dut\interface\bms_dut_v2.h'
        sources = @('dut\examples\protection_v2\bms_protection_v2.c'); includes = @('dut\interface')
    }
    v1_as_v2 = @{
        out = 'dut_v1_as_v2'; name = 'bms_dut_v2'; entry = 'bms_dut_step_v2'
        def = 'tools\bms_dut_v2.def'; header = 'dut\interface\bms_dut_v2.h'
        sources = @('dut\Core\Src\bms_protection.c', 'dut\adapters\v1_to_v2.c')
        includes = @('dut\Core\Inc', 'dut\interface')
    }
    afe_host_i2c = @{
        out = 'dut_afe_host_i2c'; name = 'bms_dut_v2'; entry = 'bms_dut_step_v2'
        header = 'dut\interface\bms_dut_v2.h'; desc = 'dut\dut_afe_host_i2c_example.json'
    }
    gauge_host_smbus = @{
        out = 'dut_gauge_host_smbus'; name = 'bms_dut_v2'; entry = 'bms_dut_step_v2'
        header = 'dut\interface\bms_dut_v2.h'; desc = 'dut\dut_gauge_host_smbus_example.json'
    }
}

# '-Targets v1,v2' through 'powershell -File' arrives as one string: split it
$Targets = @($Targets | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
foreach ($t in $Targets) {
    if (-not $spec.Contains($t)) {
        Write-Host "unknown target '$t' (v1, v2, v1_as_v2, afe_host_i2c, gauge_host_smbus)"
        exit 2
    }
}

if ($Python) { $py = @($Python) }
elseif ($env:BMS_PYTHON) { $py = @($env:BMS_PYTHON) }
elseif (Get-Command py -ErrorAction SilentlyContinue) { $py = @('py', '-3.12') }
else { $py = @('python') }
$pyExe = $py[0]
$pyArgs = @()
if ($py.Count -gt 1) { $pyArgs = $py[1..($py.Count - 1)] }

$oldPythonPath = $env:PYTHONPATH
$oldIoEncoding = $env:PYTHONIOENCODING
$env:PYTHONPATH = $repo + $(if ($oldPythonPath) { ';' + $oldPythonPath } else { '' })
$env:PYTHONIOENCODING = 'utf-8'
$codes = @()
Push-Location $repo
try {
    foreach ($name in $Targets) {
        $t = $spec[$name]
        $outDir = Join-Path $OutRoot $t.out
        $a = @('-m', 'bms_core.dut_build', 'build', '--out', $outDir, '--name', $t.name, '--entry', $t.entry,
               '--interface-header', (Join-Path $repo $t.header), "--flags=$Flags")
        if ($t.ContainsKey('desc')) {
            # a host example: its descriptor names the sources and include folders, and the builder writes the .def
            $d = Get-Content -Raw -Encoding UTF8 (Join-Path $repo $t.desc) | ConvertFrom-Json
            $sources = @($d.sources); $includes = @($d.include_dirs)
        }
        else {
            $a += @('--def', (Join-Path $repo $t.def))
            $sources = $t.sources; $includes = $t.includes
        }
        foreach ($s in $sources) { $a += @('--source', (Join-Path $repo $s)) }
        foreach ($i in $includes) { $a += @('--include', (Join-Path $repo $i)) }
        if ($t.ContainsKey('test')) { $a += @('--unit-test', (Join-Path $repo $t.test), '--unit-test-exe', $t.testExe) }
        Write-Host "== target $name -> $outDir"
        try {
            & $pyExe @pyArgs @a
            $rc = $LASTEXITCODE
        }
        catch {
            Write-Host "target ${name}: $($_.Exception.Message)"
            $rc = -1
        }
        if ($rc -notin @(0, 1, 2, 3)) {
            Write-Host "target ${name}: '$($py -join ' ')' could not run bms_core.dut_build (exit $rc); set BMS_PYTHON or pass -Python"
            $rc = 3
        }
        elseif ($rc -ne 0) {
            Write-Host "target ${name}: FAILED (exit $rc), see $outDir\build_record.json and build.log"
        }
        $codes += $rc
    }
}
finally {
    Pop-Location
    $env:PYTHONPATH = $oldPythonPath
    $env:PYTHONIOENCODING = $oldIoEncoding
}
if ($codes -contains 3) { exit 3 }
if ($codes -contains 2) { exit 2 }
if ($codes -contains 1) { exit 1 }
exit 0
