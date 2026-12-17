@echo off
REM Ask server.launch to stop the local instance through its own shutdown path so unrelated
REM Python processes keep running.
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" ".venv\Scripts\python.exe" -m server.launch stop
