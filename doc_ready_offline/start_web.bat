@echo off
setlocal
cd /d "%~dp0"

if not exist "data" mkdir "data"

if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" -c "import sys; assert sys.version_info[:2] == (3,15), 'Python 3.15.x required'"
    if errorlevel 1 goto :error

    echo Starting DocReady Offline Web App on http://127.0.0.1:8000
    "%~dp0.venv\Scripts\python.exe" -m uvicorn app:app --host 127.0.0.1 --port 8000
) else (
    py -3.15 -c "import sys; assert sys.version_info[:2] == (3,15), 'Python 3.15.x required'"
    if errorlevel 1 goto :error

    echo Starting DocReady Offline Web App on http://127.0.0.1:8000
    py -3.15 -m uvicorn app:app --host 127.0.0.1 --port 8000
)

if errorlevel 1 goto :error
exit /b 0

:error
echo.
echo Startup failed. Check Python version and requirements.
pause
exit /b 1