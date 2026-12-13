@echo off
cd /d "%~dp0"
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
echo Open http://127.0.0.1:8000 in your browser. Close this window to stop the server.
%PY% -m uvicorn medplain.web:app --host 127.0.0.1 --port 8000
pause
