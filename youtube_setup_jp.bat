@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem One-time Google sign-in for the JAPANESE Shorts channel (Korea-bound fares, Japanese videos).
rem Pick the new Japanese channel. Saves the upload permission to youtube_token_jp.json (not uploaded to GitHub).
set PY=
for %%v in (3.14 3.13 3.12 3.11 3.10) do if not defined PY py -%%v -c "import requests, pandas" >nul 2>nul && set "PY=py -%%v"
if not defined PY (where python >nul 2>nul && (set PY=python) || (set PY=py))
%PY% auto_shorts.py --setup --direction jp
echo.
pause
