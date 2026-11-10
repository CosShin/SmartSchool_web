$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create Python virtual environment.' }
    & $pythonPath -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Could not install dependencies.' }
}
Write-Host 'TTL Smart Classroom: http://localhost:8000' -ForegroundColor Green
$envArgs = if (Test-Path -LiteralPath '.env') { @('--env-file', '.env') } else { @() }
# Temporary test scripts and static assets do not require restarting the API.
& $pythonPath -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1 --reload --reload-dir backend --timeout-graceful-shutdown 5 @envArgs
