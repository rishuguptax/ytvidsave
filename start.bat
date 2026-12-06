@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
title YTVidSave
cd /d "%~dp0"

echo ==========================================================
echo    YTVidSave  -  starting local server
echo ==========================================================
echo.

rem --- find Python ---
set PY=
where python >nul 2>nul && set PY=python
if not defined PY (
  where python3 >nul 2>nul && set PY=python3
)
if not defined PY (
  echo [ERROR] Python was not found on this computer.
  echo.
  echo Install Python 3.10 or newer from https://www.python.org/downloads/
  echo ^(tick "Add Python to PATH" during installation^) and run this file again.
  echo.
  pause
  exit /b 1
)

echo Using: !PY!

rem --- install requirements if missing ---
%PY% -c "import fastapi, uvicorn, yt_dlp, httpx" >nul 2>nul
if %errorlevel% neq 0 (
  echo First run detected - installing required packages, please wait...
  echo.
  %PY% -m pip install -r requirements.txt
  if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Failed to install required packages. Check your internet connection.
    echo.
    pause
    exit /b 1
  )
)

rem --- open the browser after a short delay ---
start "YTVidSave - Browser" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8000"

echo.
echo YTVidSave is now running at:  http://127.0.0.1:8000
echo Downloaded files are saved in the "downloads" folder next to this file.
echo.
echo To stop the server, press Ctrl+C in this window or simply close it.
echo.

%PY% -m uvicorn server.main:app --host 127.0.0.1 --port 8000

echo.
echo Server stopped.
pause
