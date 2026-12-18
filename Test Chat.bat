@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\Test-Chat.ps1"
if errorlevel 1 (
  echo Could not start the comparison. Check the build output above.
  pause
  exit /b 1
)
