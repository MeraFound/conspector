@echo off
setlocal
cd /d "%~dp0"

if not exist .venv\Scripts\python.exe (
    echo Dependencies are not installed. Run install.bat first.
    pause
    exit /b 1
)

if not exist .env (
    copy .env.example .env >nul
    echo Fill in .env before starting the bot.
    pause
    exit /b 1
)

findstr /C:"PASTE_" .env >nul
if not errorlevel 1 (
    echo Replace all PASTE_NEW values in .env before starting the bot.
    pause
    exit /b 1
)

.venv\Scripts\python.exe bot.py
if errorlevel 1 pause
