# Super Telegram Bot — PowerShell ishga tushirish skripti
Set-Location $PSScriptRoot

if (-not (Test-Path ".\venv\Scripts\python.exe")) {
    Write-Host "Virtual muhit yaratilmoqda..." -ForegroundColor Yellow
    py -m venv venv
    .\venv\Scripts\pip.exe install -r requirements.txt
}

if (-not (Test-Path ".\.env")) {
    Copy-Item ".\.env.example" ".\.env"
    Write-Host ".env fayli yaratildi! Iltimos, avval .env ichiga BOT_TOKEN va ID larni kiriting." -ForegroundColor Red
    notepad.exe ".\.env"
    exit 1
}

Write-Host "Super Telegram Bot ishga tushirilmoqda..." -ForegroundColor Green
.\venv\Scripts\python.exe bot.py
