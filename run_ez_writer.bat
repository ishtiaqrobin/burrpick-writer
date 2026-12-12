@echo off
setlocal
echo ========================================
echo Amazon Blog Writer (Ez Writer Pro)
echo ========================================
echo.

cd /d "%~dp0"

REM Check for Python executable (Embedded > Virtualenv > System Python)
if exist ".\pyembd-3139\python.exe" (
    echo Using Embedded Python environment...
    .\pyembd-3139\python.exe ez_writer\app.py
) else if exist ".\venv\Scripts\python.exe" (
    echo Using Virtualenv Python...
    .\venv\Scripts\python.exe ez_writer\app.py
) else if exist ".\.venv\Scripts\python.exe" (
    echo Using .venv Python...
    .\.venv\Scripts\python.exe ez_writer\app.py
) else (
    echo Using System Python...
    python ez_writer\app.py
)

if %errorlevel% neq 0 (
    echo.
    echo An error occurred while running the application.
)

pause
