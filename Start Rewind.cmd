@echo off
setlocal DisableDelayedExpansion
set "REWIND_ROOT=%~dp0"
if not exist "%REWIND_ROOT%current.txt" goto launch
set /p "REWIND_RELEASE="<"%REWIND_ROOT%current.txt"
set "REWIND_ROOT=%REWIND_ROOT%releases\%REWIND_RELEASE%\"
:launch
if not exist "%REWIND_ROOT%runtime\python.exe" goto missing
"%REWIND_ROOT%runtime\python.exe" "%REWIND_ROOT%windows-bootstrap.py" %*
if errorlevel 1 pause
exit /b
:missing
echo Rewind's bundled runtime is missing. Extract the entire Windows ZIP first.
pause
exit /b 1
