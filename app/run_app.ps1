# Start the BMS SILS web UI (Streamlit) from the repository root.
#   .\app\run_app.ps1            -> http://localhost:8501
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $repo
$env:PYTHONPATH = $repo
py -3.12 -m streamlit run (Join-Path $repo 'app\streamlit_app.py') --server.headless true --browser.gatherUsageStats false
