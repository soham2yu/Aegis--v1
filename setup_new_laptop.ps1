Write-Host "=== AEGIS C2 v3 - New Laptop Automated Setup ===" -ForegroundColor Green

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# 1. Check Python
$pyCmd = $null
if (Get-Command py -ErrorAction SilentlyContinue) { $pyCmd = "py" }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $pyCmd = "python" }
else {
    Write-Error "Python is not installed. Please install Python 3.11-3.14 from https://www.python.org/downloads/ and check 'Add Python to PATH'."
}

# 2. Check Node.js / npm
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Write-Error "Node.js/npm is not installed. Please install Node.js 20+ from https://nodejs.org/."
}

Write-Host "[1/5] Creating Python virtual environment (.venv)..." -ForegroundColor Cyan
& $pyCmd -m venv .venv

Write-Host "[2/5] Installing Python AI, FastAPI, OpenVINO & Database dependencies..." -ForegroundColor Cyan
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

Write-Host "[3/5] Installing React Frontend packages & verifying build..." -ForegroundColor Cyan
Push-Location frontend
npm install
npm run build
Pop-Location

# 4. Pull Ollama Models if Ollama is installed
if (Get-Command ollama -ErrorAction SilentlyContinue) {
    Write-Host "[4/5] Ensuring Ollama local AI models (qwen2.5vl:3b & qwen2.5:1.5b) are pulled..." -ForegroundColor Cyan
    $ollamaProc = Get-Process ollama -ErrorAction SilentlyContinue
    if (-not $ollamaProc) {
        Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden
        Start-Sleep -Seconds 3
    }
    ollama pull qwen2.5vl:3b
    ollama pull qwen2.5:1.5b
} else {
    Write-Host "[4/5] Ollama not found (optional). Install from https://ollama.com/download for local Vision AI." -ForegroundColor Yellow
}

Write-Host "[5/5] Running AEGIS end-to-end verification tests..." -ForegroundColor Cyan
Push-Location backend
..\.venv\Scripts\python.exe -m pytest -v tests/test_aegis_pipeline.py
Pop-Location

Write-Host "=== Setup Complete! Run .\start_aegis.ps1 to launch AEGIS ===" -ForegroundColor Green
