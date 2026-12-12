@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
set "PYTHONUTF8=1"

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" j-hub.py %*
    exit /b !errorlevel!
)

where py.exe >nul 2>nul
if not errorlevel 1 (
    py -3 j-hub.py %*
    exit /b !errorlevel!
)

where python.exe >nul 2>nul
if not errorlevel 1 (
    python j-hub.py %*
    exit /b !errorlevel!
)

echo [J-hub] Python 3.10 or newer is required.
echo [J-hub] Install Python, enable "Add Python to PATH", then run start.cmd again.
pause
exit /b 1
