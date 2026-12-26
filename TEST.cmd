@echo off
setlocal
cd /d "%~dp0"
set "PM_DB_NAME="
set "PM_PRODUCTION=0"
set "P=.venv\Scripts\python.exe"
if not exist "%P%" (
  echo Run START.cmd first to install the project.
  goto failed
)
"%P%" manage.py check || goto failed
"%P%" manage.py makemigrations --check --dry-run || goto failed
"%P%" manage.py test matches -v 2 || goto failed
"%P%" -c "from importlib.util import find_spec; exit(int(not find_spec('pgserver')))"
if errorlevel 1 (
  echo Optional PostgreSQL checks require pgserver. See TESTING.md.
) else (
  "%P%" scripts\check_postgres.py || goto failed
)
echo All available checks passed.
if /i not "%1"=="--quiet" pause
exit /b 0
:failed
echo Checks failed. Review the error above.
if /i not "%1"=="--quiet" pause
exit /b 1
