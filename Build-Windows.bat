@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating Python virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo Failed to create .venv. Ensure Python 3.10-3.12 is installed and in PATH.
        pause
        exit /b 1
    )
)

echo [2/3] Installing Windows dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements-windows.txt
if errorlevel 1 (
    echo Failed to install dependencies.
    pause
    exit /b 1
)

echo [3/3] Building OCLP-Windows-Edition.exe with PyInstaller...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm OpenCore-Patcher-Windows.spec
if errorlevel 1 (
    echo PyInstaller build failed.
    pause
    exit /b 1
)

echo.
echo Build complete! Output: %~dp0dist\OCLP-Windows-Edition.exe
pause
