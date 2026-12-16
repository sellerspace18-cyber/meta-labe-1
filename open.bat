@echo off
setlocal
set "ROOT=%~dp0"

start "MetaLab Backend (8001)" cmd /k "cd /d "%ROOT%" && .\venv\Scripts\uvicorn.exe backend.main:app --port 8001"
start "MetaLab WA Bridge (8002)" cmd /k "cd /d "%ROOT%whatsapp_web_bridge" && npm start"
start "MetaLab Frontend (3000)" cmd /k "cd /d "%ROOT%frontend" && npm run dev"

echo All 3 MetaLab services are starting in separate windows.
