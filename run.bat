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

python -m reward_collector %*
set EXITCODE=%ERRORLEVEL%

if "%~1"=="" if not defined RC_NO_PAUSE pause
exit /b %EXITCODE%
