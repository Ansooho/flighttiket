@echo off
cd /d "%~dp0"
where python >nul 2>nul && (set PY=python) || (set PY=py)

rem 1) Stop the old server (and its running search) if it is still open on port 8765
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8765" ^| findstr "LISTENING"') do taskkill /PID %%a /F /T >nul 2>&1

rem 2) Copy the newest downloaded source files into this folder
%PY% update_from_downloads.py

rem 2.5) Install edge-tts (narration for shorts) if missing
%PY% -m pip install -q -U edge-tts >nul 2>nul

rem 3) Start the UI (browser opens automatically)
%PY% flight_ui.py

pause
