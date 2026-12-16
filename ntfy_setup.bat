@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Use a Python that has requests, pandas and edge-tts. Python 3.9.0 breaks edge-tts.
set PY=
for %%v in (3.14 3.13 3.12 3.11 3.10) do if not defined PY py -%%v -c "import requests, pandas, edge_tts" >nul 2>nul && set "PY=py -%%v"
if not defined PY (where python >nul 2>nul && (set PY=python) || (set PY=py))
%PY% ntfy_notify.py --setup
pause
