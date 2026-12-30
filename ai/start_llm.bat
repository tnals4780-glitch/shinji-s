@echo off
rem Double-click to use the AI: starts Ollama and the WI-Sync server, then opens the browser. See ai/README.md.
rem Keep this file in English. If the line endings change, cmd can run Korean text as commands.
setlocal
title WI-Sync
cd /d "%~dp0.."

rem Both the answer model and the embedding model run in the Ollama app. These win over the .env file.
set "WISYNC_OLLAMA_PORT=11434"
set "WISYNC_EMBED_PORT=11434"
set "OLLAMA_URL=http://127.0.0.1:11434/api/version"
set "OLLAMA_APP=%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"

set "DATA=%WISYNC_DATA_DIR%"
if not defined DATA set "DATA=%USERPROFILE%\WI-Sync"
set "PORT=%WISYNC_PORT%"
if not defined PORT if exist "%DATA%\.env" for /f "usebackq tokens=1,2 delims== " %%a in ("%DATA%\.env") do if "%%a"=="WISYNC_PORT" set "PORT=%%b"
if not defined PORT set "PORT=8000"

rem A second server would fail and stop the database of the first one. If one is running, only open the browser.
curl -s -m 3 "http://127.0.0.1:%PORT%/api/setup" | findstr /c:"needed" >nul && (
    if not "%WISYNC_OPEN%"=="0" start "" "http://localhost:%PORT%"
    exit /b
)

curl -s -m 3 -o nul "%OLLAMA_URL%" || if exist "%OLLAMA_APP%" (
    echo Starting Ollama...
    start "" "%OLLAMA_APP%"
    curl -s -o nul --retry 20 --retry-delay 1 --retry-connrefused "%OLLAMA_URL%"
)

rem First time only: copy the PostgreSQL programs installed on this PC. The installed database is not used.
set "PG="
for %%v in (16 17 18 19) do if exist "%ProgramFiles%\PostgreSQL\%%v\bin\initdb.exe" set "PG=%ProgramFiles%\PostgreSQL\%%v"
if exist "%DATA%\postgres" set "PG="
if defined DATABASE_URL set "PG="
findstr /r /b /c:"DATABASE_URL=." "%DATA%\.env" >nul 2>nul && set "PG="
if defined PG (
    echo Copying PostgreSQL programs. First time only...
    for %%f in (bin lib share) do (
        robocopy "%PG%\%%f" "%DATA%\postgres-copying\%%f" /e /nfl /ndl /njh /njs /np >nul
        if errorlevel 8 set "COPY_FAILED=1"
    )
    if not defined COPY_FAILED ren "%DATA%\postgres-copying" postgres
)

set "PY=python"
where python >nul 2>nul || set "PY=py -3"
%PY% back-end\start.py
echo.
pause
