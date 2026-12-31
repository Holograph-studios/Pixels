@echo off
REM Portable Windows launcher for Pixels (no hardcoded Python paths)
setlocal
cd /d "%~dp0\.."

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" main.py %*
    exit /b 0
)

where pythonw >nul 2>&1
if %ERRORLEVEL%==0 (
    start "" pythonw main.py %*
    exit /b 0
)

where pyw >nul 2>&1
if %ERRORLEVEL%==0 (
    start "" pyw -3 main.py %*
    exit /b 0
)

where python >nul 2>&1
if %ERRORLEVEL%==0 (
    python main.py %*
    exit /b %ERRORLEVEL%
)

echo Could not find Python 3. Install Python 3.10+ or create a .venv first.
pause
exit /b 1
