param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ScriptArgs
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Creating .venv..."
    python -m venv (Join-Path $projectRoot ".venv")
    Write-Host "Installing dependencies..."
    & (Join-Path $projectRoot ".venv\Scripts\pip.exe") install -r (Join-Path $projectRoot "requirements.txt")
}

Write-Host "Running with virtual environment interpreter:"
Write-Host "  $venvPython"

& $venvPython (Join-Path $projectRoot "scripts\scrape_jobs.py") @ScriptArgs
