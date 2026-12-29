@echo off
start "HANP-Miner Backend (8000)" cmd /k call "%~dp0start_backend.bat"
cd /d "%~dp0frontend"
start "HANP-Miner Frontend (5173)" cmd /k "npm run dev"
echo Da mo Backend (8000) va Frontend (5173). Hay truy cap http://127.0.0.1:5173

