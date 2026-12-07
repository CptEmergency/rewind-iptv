; Build with build-installers.py from the verified Windows setup ZIP.
Unicode True
Name "Rewind IPTV ${VERSION}"
OutFile "${OUTPUT}"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\RewindIPTV"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\RewindIPTV"
InstallDirRegKey HKCU "${UNINSTALL_KEY}" "InstallLocation"
SetCompressor /SOLID lzma
ShowInstDetails show
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Rewind IPTV"
VIAddVersionKey "FileDescription" "Rewind IPTV Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Copyright (c) 2026 Rewind IPTV contributors"

!include "MUI2.nsh"
!include "LogicLib.nsh"

!define MUI_ICON "${PAYLOAD}/assets/rewind.ico"
!define MUI_WELCOMEPAGE_TITLE "Install Rewind IPTV ${VERSION}"
!define MUI_WELCOMEPAGE_TEXT "Setup downloads the playback libraries and adds Desktop and Start menu shortcuts. Internet access is needed during setup.$\r$\n$\r$\nClose Rewind IPTV if it is already open. Your saved login and watch history stay on this PC."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Open Rewind IPTV"
!define MUI_FINISHPAGE_RUN_FUNCTION OpenRewind
!insertmacro MUI_PAGE_WELCOME
!define MUI_DIRECTORYPAGE_TEXT_TOP "Choose a new folder for Rewind IPTV or select its current installation folder."
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE CheckDirectory
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "Close Rewind IPTV before uninstalling. Your saved login and watch history will stay on this PC."
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function CheckDirectory
    ReadRegStr $0 HKCU "${UNINSTALL_KEY}" "InstallLocation"
    ${If} $0 != ""
    ${AndIf} $0 != $INSTDIR
    ${AndIf} ${FileExists} "$0\Uninstall Rewind.exe"
        MessageBox MB_OK|MB_ICONINFORMATION "To install in a different folder, uninstall your current copy from Windows Settings > Apps, then run setup again. Saved login and watch history will be kept." /SD IDOK
        SetErrorLevel 1
        Abort
    ${EndIf}
FunctionEnd

Section "Rewind IPTV"
    Call CheckDirectory
    InitPluginsDir
    SetOutPath "$PLUGINSDIR\Rewind"
    File /r "${PAYLOAD}/*"

    ; The installer stub is 32-bit. Use native PowerShell on 64-bit Windows.
    StrCpy $0 "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"
    ${If} ${FileExists} "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
        StrCpy $0 "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
    ${EndIf}
    DetailPrint "Preparing Rewind IPTV. This can take a few minutes."
    nsExec::ExecToLog '"$0" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$PLUGINSDIR\Rewind\windows-online-setup.ps1" -InstallDirectory "$INSTDIR\."'
    Pop $0
    ${If} $0 != "0"
        SetErrorLevel 1
        Abort "Setup could not finish. Check the details in this window and try again."
    ${EndIf}
    ClearErrors
    WriteUninstaller "$INSTDIR\Uninstall Rewind.exe"
    ${If} ${Errors}
        SetErrorLevel 1
        Abort "Rewind is installed, but Windows could not save the uninstaller. Run setup again from an account that can write to the installation folder."
    ${EndIf}
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "Rewind IPTV"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall Rewind.exe"'
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
    ${If} ${Errors}
        SetErrorLevel 1
        Abort "Rewind is installed, but Windows could not register the uninstall entry. Run setup again to retry."
    ${EndIf}
SectionEnd

Function OpenRewind
    ExecShell "open" "$SYSDIR\wscript.exe" '"$INSTDIR\Start Rewind.vbs"'
FunctionEnd

Section "Uninstall"
    ReadRegStr $0 HKCU "${UNINSTALL_KEY}" "InstallLocation"
    ${If} $0 != $INSTDIR
        Abort "Windows could not verify the installation folder. Open Settings > Apps and uninstall Rewind IPTV from there."
    ${EndIf}
    ; .NET's recursive deletion skips the targets of junctions and symlinks.
    SetOutPath "$INSTDIR"
    StrCpy $0 "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"
    nsExec::ExecToLog '"$0" -NoProfile -NonInteractive -Command "try { $$path = Join-Path (Get-Location).Path releases; if ([IO.Directory]::Exists($$path)) { [IO.Directory]::Delete($$path, $$true) } } catch { Write-Host $$_.Exception.Message; exit 1 }"'
    Pop $0
    SetOutPath "$TEMP"
    ${If} $0 != "0"
        Abort "Rewind could not remove its app files. Close Rewind IPTV and try uninstalling again."
    ${EndIf}
    Delete "$DESKTOP\Rewind IPTV.lnk"
    Delete "$SMPROGRAMS\Rewind IPTV.lnk"
    Delete "$INSTDIR\Start Rewind.cmd"
    Delete "$INSTDIR\Start Rewind.vbs"
    Delete "$INSTDIR\current.txt"
    Delete "$INSTDIR\Uninstall Rewind.exe"
    DeleteRegKey HKCU "${UNINSTALL_KEY}"
    RMDir "$INSTDIR"
SectionEnd
