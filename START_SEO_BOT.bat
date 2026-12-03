@echo off
cd /d "%~dp0"
echo Starting Legal Real-Time SEO Audit Bot...

if not exist ".venv\Scripts\streamlit.exe" (
    echo First-time setup: creating virtual environment and installing dependencies...
    set "PY_CMD=python"
    where python >nul 2>&1 || set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%PY_CMD%" -m venv .venv
    if errorlevel 1 (
        echo Python 3.12+ not found. Please install Python from https://www.python.org/downloads/
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\pip.exe" install -r requirements.txt
)

".venv\Scripts\streamlit.exe" run app.py
pause
