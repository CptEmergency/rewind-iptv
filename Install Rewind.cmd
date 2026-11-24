@echo off
setlocal DisableDelayedExpansion
if not exist "%~dp0runtime\python.exe" goto missing
"%~dp0runtime\python.exe" "%~dp0windows-bootstrap.py" --install
if errorlevel 1 goto failed
echo.
echo Installation complete. Open the Rewind IPTV Desktop or Start menu shortcut.
pause
exit /b 0
:missing
echo The runtime is missing. Extract the entire Windows ZIP before installing.
:failed
pause
exit /b 1
