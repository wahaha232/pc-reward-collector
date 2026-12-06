@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

if "%~1"=="" (
    "%~dp0RewardCollector.exe" menu
) else (
    "%~dp0RewardCollector.exe" %*
)
set EXITCODE=%ERRORLEVEL%

if "%~1"=="" if not defined RC_NO_PAUSE pause
exit /b %EXITCODE%
