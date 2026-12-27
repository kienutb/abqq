@echo off
setlocal
cd /d "%~dp0" || exit /b 1
node -e "if(process.versions.node.split('.')[0] !== '26') process.exit(1)" || (echo Install Node.js 26 & exit /b 1)
set "PY="
if defined AQBB_PYTHON if exist "%AQBB_PYTHON%" set "PY=%AQBB_PYTHON%"
if not defined PY if exist "D:\.venvs\aqbb\Scripts\python.exe" set "PY=D:\.venvs\aqbb\Scripts\python.exe"
if not defined PY if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY (
  py -3.14 -m venv .venv || py -3.13 -m venv .venv || exit /b 1
  set "PY=.venv\Scripts\python.exe"
)
"%PY%" -c "import sys; sys.exit(sys.version_info < (3, 13))" || (echo Use Python 3.13+ & exit /b 1)
"%PY%" -m pip install -r requirements.txt || exit /b 1
"%PY%" -m pip check || exit /b 1
call npm.cmd --prefix frontend ci --no-fund --no-audit || exit /b 1
if not exist .env (
  "%PY%" -c "from pathlib import Path; Path('.env').open('x', encoding='utf8').write(Path('.env.example').read_text(encoding='utf8').replace('your_gemini_api_key_here',''))" || exit /b 1
)
echo Ready. Run test.bat or run.bat.
