@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Copies the YouTube logins and keys on this PC to the clipboard as one value for GitHub Secrets (SHORTS_SECRETS),
rem so GitHub can make and upload the daily Shorts while this PC is off.
set PY=
for %%v in (3.14 3.13 3.12 3.11 3.10) do if not defined PY py -%%v -c "import requests, pandas" >nul 2>nul && set "PY=py -%%v"
if not defined PY (where python >nul 2>nul && (set PY=python) || (set PY=py))
%PY% cloud_secrets.py
echo.
pause
