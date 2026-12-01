@echo off
rem One-click setup: installs everything Ultron needs (free) and puts an Ultron icon on the Desktop.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows\install.ps1" %*
echo.
pause
