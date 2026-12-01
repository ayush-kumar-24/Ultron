@echo off
rem Gets the newest Ultron and restarts it. Your data and settings are kept.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows\update.ps1"
echo.
pause
