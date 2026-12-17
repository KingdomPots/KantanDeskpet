@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\Build-Windows.ps1"
exit /b %errorlevel%
