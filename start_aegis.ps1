Write-Host "=== AEGIS AI Military Surveillance System Launcher ===" -ForegroundColor Green

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

# Ensure Ollama is running locally if installed
if (Get-Command ollama -ErrorAction SilentlyContinue) {
    $ollamaProc = Get-Process ollama -ErrorAction SilentlyContinue
    if (-not $ollamaProc) {
        Write-Host "Starting Ollama local AI server..." -ForegroundColor Cyan
        Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden
        Start-Sleep -Seconds 2
    }
}

Write-Host "Starting AEGIS FastAPI + YOLOv8 + DeepSORT Backend (port 8000)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Root\backend'; ..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000"

Write-Host "Starting AEGIS React Command Dashboard (port 5173)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Root\frontend'; npm run dev -- --host 0.0.0.0 --port 5173"

Write-Host "AEGIS Dashboard: http://localhost:5173" -ForegroundColor Green
Write-Host "AEGIS API Docs:  http://localhost:8000/docs" -ForegroundColor Green
