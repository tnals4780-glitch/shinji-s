@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
py -3 -c "import sys;sys.exit(sys.version_info[:2]<(3,10))" >nul 2>&1
if not errorlevel 1 goto launcher
python -c "import sys;sys.exit(sys.version_info[:2]<(3,10))" >nul 2>&1
if errorlevel 1 goto missing
python "back-end\start.py" --desktop
goto finish
:launcher
py -3 "back-end\start.py" --desktop
:finish
if errorlevel 1 goto failed
popd
exit /b 0
:missing
echo Install Python 3.10+ with pip and venv. See README.md.
:failed
echo Check README.md and the message above. Press any key to close.
pause >nul
popd
exit /b 1
