# AIOps Sentinel - One-Command Windows Launcher (No Docker)
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = Join-Path $RootDir ".venv\Scripts\python.exe"

if (-not (Test-Path $PythonExe)) {
    Write-Host "Virtual environment not found. Please run setup first." -ForegroundColor Red
    exit 1
}

Write-Host "Starting FastAPI AI & Telemetry Service on http://127.0.0.1:8001 ..." -ForegroundColor Cyan
$FastApiJob = Start-Process -FilePath $PythonExe `
    -ArgumentList "-m uvicorn ai_service.main:app --host 127.0.0.1 --port 8001" `
    -WorkingDirectory $RootDir `
    -PassThru

Start-Sleep -Seconds 2
Write-Host "Starting Django Enterprise Portal on http://127.0.0.1:8000 ..." -ForegroundColor Green
Write-Host "Open your browser to: http://127.0.0.1:8000/" -ForegroundColor Yellow
Write-Host "Press Ctrl+C to stop Django (also closes FastAPI background process)." -ForegroundColor Gray

try {
    & $PythonExe "web_portal\manage.py" runserver 127.0.0.1:8000
}
finally {
    if ($FastApiJob -and -not $FastApiJob.HasExited) {
        Stop-Process -Id $FastApiJob.Id -Force -ErrorAction SilentlyContinue
        Write-Host "FastAPI service stopped." -ForegroundColor Gray
    }
}
