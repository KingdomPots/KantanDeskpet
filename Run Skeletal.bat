@echo off
setlocal
pushd "%~dp0" || exit /b 1
python "%~dp0deskpet.py" Skeletal
set "result=%errorlevel%"
popd
if not "%result%"=="0" pause
exit /b %result%
