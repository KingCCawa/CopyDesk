@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "DEST=%~1"
if not defined DEST set /p "DEST=Existing CopyDesk source folder (full path): "
if not defined DEST exit /b 1
set "DEST=%DEST:"=%"
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
set "ARGS="
if exist "%PY%" goto run
python.exe -I -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>&1
if not errorlevel 1 (
    set "PY=python.exe"
    goto run
)
set "PY=py.exe"
set "ARGS=-3.12"
:run
"%PY%" %ARGS% -I -B "%~dp0source_update.py" "%DEST%\."
set "RESULT=%ERRORLEVEL%"
if /i not "%~2"=="--check" pause
exit /b %RESULT%
