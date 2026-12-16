@echo off
setlocal

taskkill /FI "WINDOWTITLE eq MetaLab Backend (8001)" /T /F >nul 2>nul
taskkill /FI "WINDOWTITLE eq MetaLab WA Bridge (8002)" /T /F >nul 2>nul
taskkill /FI "WINDOWTITLE eq MetaLab Frontend (3000)" /T /F >nul 2>nul

echo Meta Lab service windows have been closed if they were running.
