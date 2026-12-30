@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Saves your OpenAI API key to shorts_config.json (not uploaded to GitHub) so Shorts backgrounds are made with GPT Image.
rem Copy the key first (Ctrl+C), then press Enter: the key is read from the clipboard and only its first/last characters are shown. Without a key, Shorts keep using Pexels / Wikimedia photos.
set PY=
for %%v in (3.14 3.13 3.12 3.11 3.10) do if not defined PY py -%%v -c "import requests, pandas" >nul 2>nul && set "PY=py -%%v"
if not defined PY (where python >nul 2>nul && (set PY=python) || (set PY=py))
%PY% ai_photos.py --setup
echo.
pause
