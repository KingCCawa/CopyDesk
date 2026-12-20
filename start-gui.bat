@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" gui.py
    if errorlevel 1 pause
    exit /b
)
set "PYW=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
if exist "%PYW%" (
    start "" "%PYW%" "%~dp0gui.py"
) else (
    py -3.12 gui.py
    if errorlevel 1 pause
)
