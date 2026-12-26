@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "PY="
if defined AQBB_PYTHON if exist "%AQBB_PYTHON%" set "PY=%AQBB_PYTHON%"
if not defined PY if exist "D:\.venvs\aqbb\Scripts\python.exe" set "PY=D:\.venvs\aqbb\Scripts\python.exe"
if not defined PY if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY (
  echo [LOI] Khong tim thay Python venv hop le.
  exit /b 1
)
call npm.cmd --prefix frontend run build || exit /b 1
call npm.cmd --prefix frontend test || exit /b 1
"%PY%" scripts\test_offline.py || exit /b 1
