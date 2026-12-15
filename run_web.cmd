@echo off
cd /d "%~dp0"
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
echo Open http://localhost:8000 here, or replace localhost with this PC's LAN IP on your phone.
echo Close this window to stop the server.
%PY% -m uvicorn medplain.web:app --host 0.0.0.0 --port 8000
pause
