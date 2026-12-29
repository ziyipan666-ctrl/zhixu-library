@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    where python >nul 2>nul
    if errorlevel 1 (
        py -3 -m venv .venv
    ) else (
        python -m venv .venv
    )
    if errorlevel 1 goto :failed
)
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, pypdf" >nul 2>nul
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
    if errorlevel 1 goto :failed
)
echo Open http://127.0.0.1:8001/ after startup.
".venv\Scripts\python.exe" -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8001 %*
if errorlevel 1 goto :failed
exit /b 0

:failed
echo Check that Python 3.12 or newer is installed and review the error above.
pause
exit /b 1
