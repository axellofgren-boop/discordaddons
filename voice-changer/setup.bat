@echo off
cd /d "%~dp0"
echo Setting up the voice changer (one time only)...
py -3 -m venv .venv || python -m venv .venv
if errorlevel 1 (
  echo Python was not found. Install it from python.org and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
echo.
echo Done. Double-click start.bat to run the voice changer.
pause
