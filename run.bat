@echo off
title Job Hunter & Auto-Applier
cd /d "%~dp0"

echo ========================================================
echo   Starting Job Hunter & Auto-Applier...
echo   Target Directory: %~dp0
echo   Local URL: http://127.0.0.1:8000
echo ========================================================

if not exist ".\venv\Scripts\python.exe" (
    echo Virtual environment not found. Setting up...
    python -m venv venv
    .\venv\Scripts\python -m pip install -r requirements.txt
)

start http://127.0.0.1:8000
.\venv\Scripts\python app.py
pause
