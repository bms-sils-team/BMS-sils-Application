<#
.SYNOPSIS
    Start the BMS SILS web UI (Streamlit) from the repository root.

.DESCRIPTION
    By default the UI listens on 127.0.0.1 only: open http://localhost:8501 in a browser on this PC. No other computer
    can connect. This is deliberate: the UI compiles the C sources it is given (page 2, team firmware) and loads the
    DLL into its own process, and it reads folders of this PC by path, so it must not be reachable from the network.
    app\.streamlit\config.toml sets the same address for "py -3.12 -m streamlit run app\streamlit_app.py", and the app
    itself refuses a browser that connects from another address unless LAN access was switched on with -Lan.

    -Lan is the opt-in that opens the UI to the network. WARNING: with -Lan the UI listens on every network interface,
    and anyone who can reach this PC on the network can open it, see every result and start runs. The Windows Firewall
    rules for python.exe decide who that is: a rule that allows python.exe on the Public profile lets in every network
    the PC joins. A browser on another computer still cannot attach or build firmware or open folders by path (the app
    refuses that for every browser that is not on this PC). Use -Lan only on a network you trust, only while you need
    it, and stop the UI with Ctrl+C afterwards.

.PARAMETER Lan
    Listen on all network interfaces and let browsers on other computers use the UI (read the warning above first).

.PARAMETER Port
    TCP port of the UI (default 8501).

.PARAMETER PrintCommand
    Print the address, the port, the LAN setting and the command line the UI would be started with, and exit without
    starting it.

.EXAMPLE
    .\app\run_app.ps1
    The UI on http://localhost:8501, for this PC only.

.EXAMPLE
    .\app\run_app.ps1 -Lan
    The UI also on http://<this PC's address>:8501 for the network (read the warning above first).
#>
[CmdletBinding()]
param(
    [switch]$Lan,
    [ValidateRange(1, 65535)][int]$Port = 8501,
    [switch]$PrintCommand
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$address = if ($Lan) { '0.0.0.0' } else { '127.0.0.1' }
$allowLan = if ($Lan) { '1' } else { '0' }
$stArgs = @('-3.12', '-m', 'streamlit', 'run', (Join-Path $repo 'app\streamlit_app.py'),
    '--server.address', $address, '--server.port', "$Port", '--server.headless', 'true',
    '--server.enableXsrfProtection', 'true', '--browser.gatherUsageStats', 'false')

if ($PrintCommand) {
    Write-Output "address=$address"
    Write-Output "port=$Port"
    Write-Output "allow_lan=$allowLan"
    Write-Output ("command=py " + ($stArgs -join ' '))
    exit 0
}

if ($Lan) {
    Write-Warning ("LAN access is ON: the BMS SILS UI listens on all network interfaces (port $Port). Anyone who can " +
        "reach this PC on the network can open it, see every result and start runs; the Windows Firewall rules for " +
        "python.exe decide who that is. Browsers on other computers cannot attach or build firmware or open folders by " +
        "path. Use this only on a network you trust and stop the UI with Ctrl+C when you are done. Without -Lan the UI " +
        "serves this PC only.")
} else {
    Write-Host "BMS SILS UI: http://localhost:$Port (this PC only; -Lan opens it to the network, see: Get-Help .\app\run_app.ps1 -Detailed)"
}

# the environment and the folder are restored when the UI stops (also after Ctrl+C), so the calling shell keeps its own
$saved = @{ PYTHONPATH = $env:PYTHONPATH; BMS_SILS_ALLOW_LAN = $env:BMS_SILS_ALLOW_LAN }
$code = 0
Push-Location $repo
try {
    $env:PYTHONPATH = $repo
    if ($Lan) { $env:BMS_SILS_ALLOW_LAN = '1' } else { Remove-Item Env:BMS_SILS_ALLOW_LAN -ErrorAction SilentlyContinue }
    & py @stArgs
    $code = $LASTEXITCODE
} finally {
    Pop-Location
    foreach ($name in $saved.Keys) {
        if ($null -eq $saved[$name]) { Remove-Item "Env:$name" -ErrorAction SilentlyContinue }
        else { Set-Item -Path "Env:$name" -Value $saved[$name] }
    }
}
exit $code
