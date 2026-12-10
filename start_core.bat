@echo off
REM Start Trapper (Luna's server) on this PC. Double-click, or run from a terminal.
cd /d "%~dp0"
if exist venv-win\Scripts\python.exe (set PY=venv-win\Scripts\python.exe) else (set PY=python)
echo Checking Python packages...
%PY% -m pip install -q -r requirements-core.txt
echo.
echo Trapper starting - open http://localhost:8765 in your browser
echo Press Ctrl+C to stop.
%PY% -m core
pause
