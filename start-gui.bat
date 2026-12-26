@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PYTHONPATH="
set "PYTHONHOME="
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto ready
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%PY%" goto ready
python.exe -I -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>&1
if not errorlevel 1 (
    set "PY=python.exe"
    goto ready
)
set "PY=py.exe"
set "ARGS=-3.12"
goto launch
:ready
set "ARGS="
:launch
echo [CopyDesk] Source folder: "%CD%"
"%PY%" %ARGS% -B -c "from core.version import VERSION; import sys; print('CopyDesk v'+VERSION, sys.executable, flush=True); import PySide6.QtWidgets, requests, websocket, python_socks, socks"
if errorlevel 1 goto deps
if /i "%~1"=="--check" goto done
"%PY%" %ARGS% -B "%CD%\gui.py"
if errorlevel 1 goto failed
:done
popd
exit /b 0
:deps
echo Check Python 3.12 and the local environment. To install missing packages:
echo "%PY%" %ARGS% -m pip install -r requirements.txt
:failed
if /i not "%~1"=="--check" pause
popd
exit /b 1
