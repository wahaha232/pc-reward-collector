@echo off
setlocal
cd /d "%~dp0"

rem Window interface (portable build). The EXE is built --windowed, so start it
rem and let this CMD window close; progress is in the window and runtime\run_*\console.log.
start "" "%~dp0RewardCollector.exe" gui
exit /b 0
