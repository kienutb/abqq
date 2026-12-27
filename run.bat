@echo off
chcp 65001 >nul
setlocal EnableExtensions

set "PROJECT_DIR=%~dp0"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"
cd /d "%PROJECT_DIR%"

set "PORT=9000"
set "OPEN_BROWSER=1"
set "RELOAD_FLAG="

for %%A in (%*) do (
    if /i "%%~A"=="--no-browser" (
        set "OPEN_BROWSER=0"
    ) else if /i "%%~A"=="--reload" (
        set "RELOAD_FLAG=--reload --reload-dir app"
    ) else (
        echo %%~A| findstr /r "^[0-9][0-9]*$" >nul && set "PORT=%%~A"
    )
)

title AQBB - He thong Xay dung Ngan hang Cau hoi Thi (Port %PORT%)

echo ======================================================================
echo    AQBB - ASSESSMENT QUESTION BANK BUILDER
echo    He thong Xay dung Ngan hang Cau hoi Thi (QD-1059 / BM-NHCHT-01)
echo ======================================================================
echo.

REM 1. Tim Python Virtualenv hop le (co san uvicorn)
set "PYTHON_CMD="
if defined AQBB_PYTHON call :try_python "%AQBB_PYTHON%"
if not defined PYTHON_CMD call :try_python "D:\.venvs\aqbb\Scripts\python.exe"
if not defined PYTHON_CMD call :try_python "%PROJECT_DIR%\.venv\Scripts\python.exe"
if not defined PYTHON_CMD call :try_python "C:\venvs\aqbb\Scripts\python.exe"
if not defined PYTHON_CMD call :try_python "%LOCALAPPDATA%\AQBB\.venv\Scripts\python.exe"
if not defined PYTHON_CMD call :try_python "%PROJECT_DIR%\..\nhcht\.venv\Scripts\python.exe"
if not defined PYTHON_CMD (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        echo %%P | findstr /i "WindowsApps" >nul
        if errorlevel 1 call :try_python "%%P"
    )
)

if not defined PYTHON_CMD (
    echo [LOI] Khong tim thay moi truong Python co cai uvicorn/fastapi!
    echo Vui long tao .venv hoac cai dat goi: pip install -r requirements.txt
    echo.
    if "%OPEN_BROWSER%"=="1" pause
    exit /b 1
)

echo [INFO] Python: %PYTHON_CMD%

REM 2. Chuan bi thu muc du lieu & cap nhat schema DB (Alembic)
if not exist "%PROJECT_DIR%\data" mkdir "%PROJECT_DIR%\data" >nul 2>&1
if not exist "%PROJECT_DIR%\data\uploads" mkdir "%PROJECT_DIR%\data\uploads" >nul 2>&1
if not exist "%PROJECT_DIR%\data\banks" mkdir "%PROJECT_DIR%\data\banks" >nul 2>&1
"%PYTHON_CMD%" -m alembic upgrade head >nul 2>&1

REM 3. Kiem tra neu cong da duoc su dung
netstat -ano | findstr /r /c:"127\.0\.0\.1:%PORT% .*LISTENING" /c:":%PORT% .*LISTENING" >nul 2>&1
if not errorlevel 1 (
    echo [INFO] Ung dung da dang chay tai http://127.0.0.1:%PORT%
    if "%OPEN_BROWSER%"=="1" start "" "http://127.0.0.1:%PORT%"
    exit /b 0
)

echo.
echo ======================================================================
echo  Ung dung dang khoi dong tai: http://127.0.0.1:%PORT%
echo  API Docs (Swagger):          http://127.0.0.1:%PORT%/docs
echo  Nhan Ctrl + C de dung ung dung.
echo ======================================================================
echo.

REM 4. Tu dong mo trinh duyet sau khi server bat dau lang nghe
if "%OPEN_BROWSER%"=="1" (
    start "" /b cmd /c "ping -n 3 127.0.0.1 >nul && start http://127.0.0.1:%PORT%"
)

REM 5. Khoi chay Uvicorn server
"%PYTHON_CMD%" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT% %RELOAD_FLAG%
set "EXIT_CODE=%errorlevel%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [CANH BAO] Ung dung da dung voi ma loi %EXIT_CODE%.
    if "%OPEN_BROWSER%"=="1" pause
)
exit /b %EXIT_CODE%

:try_python
if defined PYTHON_CMD goto :eof
set "CAND=%~1"
if not exist "%CAND%" goto :eof
"%CAND%" -c "import uvicorn, fastapi" >nul 2>&1
if not errorlevel 1 set "PYTHON_CMD=%CAND%"
goto :eof
