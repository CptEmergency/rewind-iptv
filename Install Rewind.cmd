@echo off
setlocal DisableDelayedExpansion
if not exist "%~dp0runtime\python.exe" goto online
if not exist "%~dp0bundle-manifest.json" goto online
"%~dp0runtime\python.exe" "%~dp0windows-bootstrap.py" --install
if errorlevel 1 goto failed
echo.
echo Installation complete. Open the Rewind IPTV Desktop or Start menu shortcut.
pause
exit /b 0
:online
if not exist "%~dp0windows-online-setup.ps1" goto missing
echo Preparing the Windows runtime. Internet access is needed on first install.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0windows-online-setup.ps1"
if errorlevel 1 goto failed
echo.
echo Installation complete. Open the Rewind IPTV Desktop or Start menu shortcut.
pause
exit /b 0
:missing
echo Setup files are missing. Extract the entire ZIP and run Install Rewind.cmd again.
:failed
pause
exit /b 1
