@echo off
cd /d "%~dp0backend"
set PY_CMD=python
if exist "C:\Users\Khanh\AppData\Local\Python\bin\python.exe" (
    set PY_CMD="C:\Users\Khanh\AppData\Local\Python\bin\python.exe"
)
echo Starting FastAPI backend on http://127.0.0.1:8000 ...
%PY_CMD% -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause

