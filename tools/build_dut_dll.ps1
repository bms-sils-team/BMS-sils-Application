<#
.SYNOPSIS
  Build the DUT DLLs for the Tier A tick-level harness and record provenance.

  Targets (all built by default):
    v1        dut/Core (unchanged example DUT)            -> build/dut/bms_protection.dll + unit-test exe
    v2        dut/examples/protection_v2 (native v2 DUT)  -> build/dut_v2/bms_dut_v2.dll
    v1_as_v2  dut/Core wrapped by dut/adapters/v1_to_v2.c -> build/dut_v1_as_v2/bms_dut_v2.dll

.PARAMETER Targets  Subset of v1, v2, v1_as_v2 (default: all)
.PARAMETER Flags    Extra cl flags (default: /O2 /fp:precise). Use '/fp:fast' only for the documented negative experiment.

  DLLs are linked with /Brepro so that the same source + flags give the same SHA-256 (reproducible evidence).
#>
param(
    [string[]]$Targets = @('v1', 'v2', 'v1_as_v2'),
    [string]$Flags = '/O2 /fp:precise'
)
$ErrorActionPreference = 'Stop'
$vcvars = 'C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat'
if (-not (Test-Path $vcvars)) { throw "vcvars64.bat not found: $vcvars" }
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

# cl prints a localized banner on stderr ("... 컴파일러 버전 19.44.35215 ..."): match the number, not the word.
$banner = (cmd /c "`"$vcvars`" >nul 2>&1 && cl 2>&1") -join "`n"
$m = [regex]::Match($banner, '(\d{2}\.\d{2}\.\d{4,6})')
$clver = if ($m.Success) { $m.Groups[1].Value } else { 'unknown' }

$spec = @{
    v1 = @{
        out = 'build\dut'; dll = 'bms_protection.dll'; def = 'tools\bms_protection.def'
        sources = @('dut\Core\Src\bms_protection.c'); headers = @('dut\Core\Inc\bms_protection.h')
        includes = @('dut\Core\Inc'); interface = 'bms_protection_caller_step/v1'
        test = 'tests\unit\test_bms_protection.c'
    }
    v2 = @{
        out = 'build\dut_v2'; dll = 'bms_dut_v2.dll'; def = 'tools\bms_dut_v2.def'
        sources = @('dut\examples\protection_v2\bms_protection_v2.c'); headers = @('dut\interface\bms_dut_v2.h')
        includes = @('dut\interface'); interface = 'bms_dut_step_v2/v2'
    }
    v1_as_v2 = @{
        out = 'build\dut_v1_as_v2'; dll = 'bms_dut_v2.dll'; def = 'tools\bms_dut_v2.def'
        sources = @('dut\Core\Src\bms_protection.c', 'dut\adapters\v1_to_v2.c')
        headers = @('dut\Core\Inc\bms_protection.h', 'dut\interface\bms_dut_v2.h')
        includes = @('dut\Core\Inc', 'dut\interface'); interface = 'bms_dut_step_v2/v2 (adapter over v1)'
    }
}

function Sha256([string]$Path) { (Get-FileHash $Path -Algorithm SHA256).Hash.ToLower() }

foreach ($name in $Targets) {
    if (-not $spec.ContainsKey($name)) { throw "unknown target '$name' (v1, v2, v1_as_v2)" }
    $t = $spec[$name]
    $outDir = Join-Path $repo $t.out
    New-Item -ItemType Directory -Force $outDir | Out-Null
    $srcs = ($t.sources | ForEach-Object { "`"$(Join-Path $repo $_)`"" }) -join ' '
    $incs = ($t.includes | ForEach-Object { "/I `"$(Join-Path $repo $_)`"" }) -join ' '
    $def = Join-Path $repo $t.def
    $cmd = "`"$vcvars`" >nul 2>&1 && cd /d `"$outDir`" && " +
           "cl /nologo /W4 /WX /TC $Flags $incs /LD $srcs /Fe:$($t.dll) /link /DEF:`"$def`" /Brepro"
    if ($t.ContainsKey('test')) {
        $test = Join-Path $repo $t.test
        $cmd += " && cl /nologo /W4 /WX /TC $Flags $incs $srcs `"$test`" /Fe:bms_protection_tests.exe"
    }
    cmd /c $cmd
    if ($LASTEXITCODE -ne 0) { throw "build failed for target $name (exit $LASTEXITCODE)" }

    $artifacts = @(@{ path = $t.dll; sha256 = Sha256 (Join-Path $outDir $t.dll) })
    if ($t.ContainsKey('test')) {
        $artifacts += @{ path = 'bms_protection_tests.exe'; sha256 = Sha256 (Join-Path $outDir 'bms_protection_tests.exe') }
    }
    $rec = [ordered]@{
        built_utc = (Get-Date).ToUniversalTime().ToString('o')
        target    = $name
        interface = $t.interface
        compiler  = "MSVC cl $clver (x64)"
        flags     = "/W4 /WX /TC $Flags"
        sources   = @(($t.sources + $t.headers) | ForEach-Object { @{ path = ($_ -replace '\\', '/'); sha256 = Sha256 (Join-Path $repo $_) } })
        artifacts = $artifacts
    }
    # UTF-8 WITHOUT BOM (Set-Content -Encoding UTF8 adds one on Windows PowerShell 5.1)
    [System.IO.File]::WriteAllText((Join-Path $outDir 'build_record.json'), ($rec | ConvertTo-Json -Depth 5), (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "built $name -> $outDir\$($t.dll) (cl $clver, flags $Flags)"

    if ($t.ContainsKey('test')) {
        & (Join-Path $outDir 'bms_protection_tests.exe')
        if ($LASTEXITCODE -ne 0) { throw "unit test failed for target $name (exit $LASTEXITCODE)" }
    }
}
