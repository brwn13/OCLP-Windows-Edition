@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "OpenCore-Patcher-Windows.py" %*
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "OpenCore-Patcher-Windows.py" %*
) else (
    python "OpenCore-Patcher-Windows.py" %*
)
