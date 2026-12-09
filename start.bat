@echo off
set PYTHONUTF8=1
cd /d "%~dp0"
if exist ".runtime\tools\python.exe" (
    ".runtime\tools\python.exe" app.py
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" app.py
) else (
    echo Install Python and dependencies first. See README.md.
)
pause
