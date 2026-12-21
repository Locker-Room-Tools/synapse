@echo off
setlocal DisableDelayedExpansion
set "runner=%USERPROFILE%\.local\bin\uv.exe"
if not exist "%runner%" for %%i in (uv.exe) do set "runner=%%~$PATH:i"
if not defined runner (
  echo Install uv and reconnect Synapse. 1>&2
  exit /b 1
)
"%runner%" --no-config run --no-project --isolated --no-env-file --managed-python --python 3.12 python -I -S "%~dp0bootstrap.py"
exit /b %errorlevel%
