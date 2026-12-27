@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv
  if errorlevel 1 goto error
)
".venv\Scripts\python.exe" -c "import django, psycopg, waitress, whitenoise, tzdata, PIL, segno, twilio, requests, websockets" >nul 2>&1
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto error
)
".venv\Scripts\python.exe" start.py %*
if errorlevel 1 goto error
exit /b 0
:error
echo See TESTING.md for Python setup and troubleshooting.
pause
exit /b 1
