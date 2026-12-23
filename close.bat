@echo off
setlocal

echo Closing MetaLab services...

taskkill /FI "WINDOWTITLE eq MetaLab_Backend_8001*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq MetaLab_WA_Bridge_8002*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq MetaLab_Frontend_3000*" /T /F >nul 2>&1

echo MetaLab services closed.
endlocal