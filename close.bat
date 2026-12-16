@echo off
setlocal
for %%P in (8001 8002 3000) do (
  for /f "tokens=5" %%A in ('netstat -ano ^| findstr /R ":%%P .*LISTENING"') do (
    taskkill /F /T /PID %%A >nul 2>&1
  )
)
echo Stopped MetaLab services on ports 8001, 8002, and 3000.
pause
