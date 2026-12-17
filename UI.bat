@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

where pythonw >nul 2>nul
if errorlevel 1 (
    echo Python not found in PATH.
    pause
    exit /b 1
)

rem Window interface only: pythonw has no console, so this CMD window closes
rem right away. The live progress is in the window's log and in
rem runtime\run_*\console.log.
start "" pythonw -m reward_collector gui
exit /b 0
