@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3.10 -m venv .venv
    if errorlevel 1 goto failed
)
if /i "%~1"=="nas" (
    ".venv\Scripts\python.exe" scripts\prepare_nas.py
    if errorlevel 1 goto failed
    exit /b 0
)
".venv\Scripts\python.exe" -c "import flask, PIL, pillow_heif, waitress, tzdata" >nul 2>nul
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto failed
)
if /i "%~1"=="access" (
    ".venv\Scripts\python.exe" -m menu --show-access
    if errorlevel 1 goto failed
    exit /b 0
)
if /i "%~1"=="--no-open" (
    ".venv\Scripts\python.exe" -m menu
) else (
    ".venv\Scripts\python.exe" -m menu --open
)
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo Family Menu could not start. See the error above.
if "%~1"=="" pause
exit /b 1
