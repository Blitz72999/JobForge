@echo off
setlocal
cd /d "%~dp0"
set "prepared="
if not exist ".venv\Scripts\pythonw.exe" goto setup
if not exist ".venv\desktop-ready" goto setup
findstr /x /l "pythonw.exe" ".venv\desktop-ready" >nul && goto fallback
if exist ".venv\Scripts\JobForge.exe" goto launch
:setup
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0SETUP_JOBFORGE.ps1"
if errorlevel 1 (
  pause
  exit /b 1
)
set "prepared=--prepared"
findstr /x /l "pythonw.exe" ".venv\desktop-ready" >nul && goto fallback
:launch
start "" ".venv\Scripts\JobForge.exe" %prepared%
exit /b
:fallback
start "" ".venv\Scripts\pythonw.exe" -m server.launch %prepared%
