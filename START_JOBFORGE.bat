@echo off
REM Choose the recorded Windows host when setup has already completed. Missing prerequisites send
REM us through PowerShell first.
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
REM The launcher can skip duplicate preparation work during this first start.
set "prepared=--prepared"
findstr /x /l "pythonw.exe" ".venv\desktop-ready" >nul && goto fallback
:launch
start "" ".venv\Scripts\JobForge.exe" %prepared%
exit /b
REM Use the windowless Python entry point when setup could not build the named Windows host.
:fallback
start "" ".venv\Scripts\pythonw.exe" -m server.launch %prepared%
