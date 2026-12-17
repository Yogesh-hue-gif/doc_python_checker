@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo ==========================================================
echo DocReady Offline - Build CPython 3.15 Windows x64 wheelhouse
echo ==========================================================

where py >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python launcher 'py' was not found.
  echo Install CPython 3.15 x64 from the official installer first.
  exit /b 1
)
py -3.15 -c "import sys,struct; print(sys.version); print(struct.calcsize('P')*8); assert sys.version_info[:2]==(3,15); assert struct.calcsize('P')==8" 
if errorlevel 1 (
  echo ERROR: This script requires 64-bit CPython 3.15.
  exit /b 1
)

py -3.15 -m pip install --upgrade pip
if errorlevel 1 exit /b 1

if not exist wheelhouse mkdir wheelhouse
echo.
echo Downloading core + desktop + optional ML wheels...
echo This step requires an INTERNET-CONNECTED Windows PC.
py -3.15 -m pip download --only-binary=:all: --dest wheelhouse -r requirements-py315-win_amd64.txt
if errorlevel 1 (
  echo.
  echo ERROR: At least one package has no compatible binary wheel.
  echo Do NOT use source archives for the air-gapped install.
  echo See WHEELHOUSE_STATUS.md and retry after package support is available.
  exit /b 2
)

echo.
echo Downloading required offline test tooling...
py -3.15 -m pip download --only-binary=:all: --dest wheelhouse -r requirements-test.txt
if errorlevel 1 (
  echo ERROR: Test tooling could not be downloaded. The verifier requires pytest/httpx.
  echo Do not treat this wheelhouse as verified.
  exit /b 3
)

py -3.15 make_wheelhouse_manifest.py
if errorlevel 1 exit /b 1
echo.
echo Download complete. Now run verify_wheelhouse.bat.
exit /b 0
