@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
if not defined AQBB_PYTHON set "AQBB_PYTHON=D:\.venvs\aqbb\Scripts\python.exe"
if not exist "%AQBB_PYTHON%" (
  echo [LOI] Thieu Python. Hay dat AQBB_PYTHON tro den python.exe cua du an.
  exit /b 1
)
set "MODE="
if /i "%~1"=="--if-changed" set "MODE=--if-changed"
"%AQBB_PYTHON%" scripts\coordinate_ag.py %MODE%
exit /b %errorlevel%
