@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
.venv\Scripts\python.exe scripts\test_offline.py || exit /b 1
call npm.cmd --prefix frontend run build || exit /b 1
