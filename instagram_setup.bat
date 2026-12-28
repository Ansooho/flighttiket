@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem One-time Instagram setup for the KOREAN Shorts (Japan-bound fares): paste the token from your Meta app.
rem Saves it to instagram_config.json (not uploaded to GitHub) and, if Supabase is set up, for the phone dashboard too.
set PY=
for %%v in (3.14 3.13 3.12 3.11 3.10) do if not defined PY py -%%v -c "import requests, pandas" >nul 2>nul && set "PY=py -%%v"
if not defined PY (where python >nul 2>nul && (set PY=python) || (set PY=py))
%PY% instagram_upload.py --setup
echo.
pause
