# Start the simulator on Windows 11 (PowerShell).
# Creates the venv in .venv on first run and installs requirements.txt when it
# changed. Extra arguments are passed on, e.g.:  deploy\run.ps1 --config my.yaml
#
# If scripts are blocked, run once:  Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
# or start with:  powershell -ExecutionPolicy Bypass -File deploy\run.ps1
$ErrorActionPreference = "Stop"

Set-Location (Join-Path $PSScriptRoot "..")
$venvPython = Join-Path ".venv" "Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Creating virtual environment in .venv ..."
    # py launcher (python.org installer); falls back to python on PATH
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv .venv } else { python -m venv .venv }
    if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment (is Python 3.11+ installed?)" }
}

$marker = Join-Path ".venv" ".installed"
if (-not (Test-Path $marker) -or ((Get-Item "requirements.txt").LastWriteTime -gt (Get-Item $marker).LastWriteTime)) {
    Write-Host "Installing requirements ..."
    & $venvPython -m pip install --upgrade pip
    & $venvPython -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
    New-Item -ItemType File -Force $marker | Out-Null
}

& $venvPython -m simulator @args
exit $LASTEXITCODE
