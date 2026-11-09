@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

rem Window interface (portable build). This CMD window keeps showing the live progress.
"%~dp0RewardCollector.exe" gui
set EXITCODE=%ERRORLEVEL%
exit /b %EXITCODE%
