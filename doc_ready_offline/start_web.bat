@echo off
setlocal
cd /d "%~dp0"
if not exist "data" mkdir "data"
set "PY=py -3.15"
if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
%PY% -c "import sys; assert sys.version_info[:2]==(3,15), 'DocReady deployment requires Python 3.15.x'"
if errorlevel 1 (
  echo ERROR: Python 3.15 is required. Run install_offline.bat first.
  pause
  exit /b 1
)
echo Starting DocReady Offline Web App on http://127.0.0.1:8000
echo Initial login: admin / ChangeMe123!  Change this password before operational use.
"%PY%" -m uvicorn app:app --host 127.0.0.1 --port 8000
if errorlevel 1 (
  echo.
  echo Startup failed. Check requirements and Python version.
  pause
)
