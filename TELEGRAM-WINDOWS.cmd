@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
where py.exe >nul 2>nul
if not errorlevel 1 (
  py -3 scripts\telegram_setup.py
  goto done
)
where python.exe >nul 2>nul
if not errorlevel 1 (
  python scripts\telegram_setup.py
  goto done
)
echo Install Python 3.11 or later from https://www.python.org/downloads/
exit /b 1
:done
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
