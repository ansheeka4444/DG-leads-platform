@echo off
REM ---------------------------------------------------------------------
REM  Dhampur Green lead dashboard - one-click start.
REM  Double-click this file after restarting the computer. It starts the
REM  server and opens http://localhost:8000 in your browser.
REM  Keep the black window open while you use the dashboard; close it to stop.
REM ---------------------------------------------------------------------
title Dhampur Green Lead Dashboard
cd /d "%~dp0"

set "PY=%~dp0..\venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%~dp0venv\Scripts\python.exe"
if not exist "%PY%" (
    echo Python environment not found. Creating it, this takes a few minutes...
    python -m venv "%~dp0..\venv" || goto :fail
    set "PY=%~dp0..\venv\Scripts\python.exe"
)

REM Install anything missing from requirements.txt (quick when up to date).
"%PY%" -m pip install -q -r requirements.txt || goto :fail

REM Build the dashboard if it has never been built.
if not exist "frontend-next\out\index.html" (
    echo Building the dashboard...
    pushd frontend-next
    call npm install || goto :fail
    call npm run build || goto :fail
    popd
)

REM Already running? Just open the browser.
netstat -ano | findstr /R /C:":8000 .*LISTENING" >nul
if %errorlevel%==0 (
    echo The dashboard is already running.
    start "" http://localhost:8000
    timeout /t 3 >nul
    exit /b 0
)

REM Online link (free Cloudflare tunnel) - only when DASHBOARD_PASSWORD is set in .env.
start "" /min powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0..\tools\keep_online.ps1"

echo Starting the Dhampur Green dashboard on http://localhost:8000 ...
start "" /b cmd /c "timeout /t 4 >nul & start "" http://localhost:8000"
"%PY%" -m uvicorn app:app --host 127.0.0.1 --port 8000
exit /b 0

:fail
echo.
echo Something went wrong - see the message above.
pause
exit /b 1
