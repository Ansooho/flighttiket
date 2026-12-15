@echo off
cd /d "%~dp0"
where python >nul 2>nul && (set PY=python) || (set PY=py)

rem Everything below is one block: cmd reads it all before running it,
rem so the git update in step 2 can safely replace this .bat file.
rem No round brackets in the comments inside the block, or cmd ends the block early.
(
rem Step 1: stop the old server and its running search if it is still open on port 8765
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8765" ^| findstr "LISTENING"') do taskkill /PID %%a /F /T >nul 2>&1

rem Step 2: get the latest code from GitHub with a fast-forward git pull, skipped if files were edited here
%PY% update_from_github.py

rem Step 2.5: install edge-tts for shorts narration if missing
%PY% -m pip install -q -U edge-tts >nul 2>nul

rem Step 3: start the UI, the browser opens automatically
%PY% flight_ui.py

pause
exit /b
)
