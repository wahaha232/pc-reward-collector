@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

where python >nul 2>nul
if errorlevel 1 (
    echo Python not found in PATH.
    pause
    exit /b 1
)

rem Window interface. This CMD window stays open and keeps showing the live
rem progress, the same lines as the window's log.
python -m reward_collector gui
set EXITCODE=%ERRORLEVEL%
exit /b %EXITCODE%
