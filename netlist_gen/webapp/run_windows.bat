@echo off
rem Start the netgen web front end on Windows.
rem Creates a local virtual environment on first run, then opens http://127.0.0.1:8050/
rem Optional: set NGSPICE=C:\path\to\ngspice_con.exe before running if ngspice is not in C:\Spice64\bin
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    echo Creating virtual environment in %~dp0.venv
    py -3 -m venv .venv || python -m venv .venv || goto :nopython
    .venv\Scripts\python.exe -m pip install --upgrade pip >nul
    .venv\Scripts\python.exe -m pip install -r requirements.txt || goto :fail
)
.venv\Scripts\python.exe server.py %*
goto :eof
:nopython
echo Python 3 not found. Install it from https://www.python.org/downloads/ (tick "Add python.exe to PATH").
pause
goto :eof
:fail
echo pip install failed.
pause
