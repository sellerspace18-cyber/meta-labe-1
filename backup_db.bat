@echo off
setlocal
set "ROOT=%~dp0"

pushd "%ROOT%"
"%ROOT%venv\Scripts\python.exe" -m database.backup backup
set "RESULT=%errorlevel%"
popd
exit /b %RESULT%
