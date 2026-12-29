@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Makes today's Shorts from the latest daily search and uploads them now (same as after the 05:20 search):
rem YouTube, and Instagram Reels for the Korean video once instagram_setup.bat is done.
rem Add --no-upload to only make the videos into data\auto_shorts\ without uploading.
set PY=
for %%v in (3.14 3.13 3.12 3.11 3.10) do if not defined PY py -%%v -c "import requests, pandas" >nul 2>nul && set "PY=py -%%v"
if not defined PY (where python >nul 2>nul && (set PY=python) || (set PY=py))
%PY% auto_shorts.py %*
echo.
pause
