# Shaxsiy akkountga (Userbot) bir martalik kirish skripti
Set-Location $PSScriptRoot

if (-not (Test-Path ".\.env")) {
    Copy-Item ".\.env.example" ".\.env"
    Write-Host "Avval .env faylida TG_API_ID va TG_API_HASH ni to'ldiring!" -ForegroundColor Red
    notepad.exe ".\.env"
    exit 1
}

.\venv\Scripts\python.exe userbot_login.py
