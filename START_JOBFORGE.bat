@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" goto setup
if exist ".venv\desktop-ready" goto launch
:setup
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0SETUP_JOBFORGE.ps1"
if errorlevel 1 (
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m server.launch --prepared
exit /b
:launch
start "" ".venv\Scripts\pythonw.exe" -m server.launch
