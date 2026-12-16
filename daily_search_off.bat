@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Removes the daily search task from Windows Task Scheduler. Results in data are kept.
set PY=
for %%v in (3.14 3.13 3.12 3.11 3.10) do if not defined PY py -%%v -c "import requests, pandas" >nul 2>nul && set "PY=py -%%v"
if not defined PY (where python >nul 2>nul && (set PY=python) || (set PY=py))
%PY% daily_search.py --uninstall
pause
