@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || goto failed
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -File ".\bootstrap.ps1"
if errorlevel 1 goto failed
popd
exit /b 0
:failed
echo Check README.md and the message above. Press any key to close.
pause >nul
exit /b 1
