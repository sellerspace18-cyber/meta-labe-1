@echo off
setlocal
set "ROOT=%~dp0"

pushd "%ROOT%"
"%ROOT%venv\Scripts\python.exe" -m database.backup restore %*
set "RESULT=%errorlevel%"
popd
exit /b %RESULT%
