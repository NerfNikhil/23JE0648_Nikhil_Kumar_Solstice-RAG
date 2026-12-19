@echo off
cd /d "%~dp0"
set MODE=demo
set REDIS_URL=
if not exist .venv\Scripts\python.exe (
  py -3.12 -m venv .venv || py -3 -m venv .venv || goto fail
)
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto fail
echo Open http://127.0.0.1:8000 once the server starts.
.venv\Scripts\python.exe -m uvicorn app:app --port 8000
:fail
pause
