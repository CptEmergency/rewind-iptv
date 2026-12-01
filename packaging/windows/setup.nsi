; Build with build-installers.py from the verified Windows setup ZIP.
Unicode True
Name "Rewind IPTV ${VERSION}"
OutFile "${OUTPUT}"
RequestExecutionLevel user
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
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_LANGUAGE "English"

Section "Rewind IPTV"
    InitPluginsDir
    SetOutPath "$PLUGINSDIR\Rewind"
    File /r "${PAYLOAD}/*"

    ; The installer stub is 32-bit. Use native PowerShell on 64-bit Windows.
    StrCpy $0 "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"
    ${If} ${FileExists} "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
        StrCpy $0 "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
    ${EndIf}
    DetailPrint "Preparing Rewind IPTV. This can take a few minutes."
    nsExec::ExecToLog '"$0" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$PLUGINSDIR\Rewind\windows-online-setup.ps1"'
    Pop $0
    ${If} $0 != "0"
        SetErrorLevel 1
        Abort "Setup could not finish. Check the details in this window and try again."
    ${EndIf}
SectionEnd

Function OpenRewind
    ExecShell "open" "$SYSDIR\wscript.exe" '"$LOCALAPPDATA\Programs\RewindIPTV\Start Rewind.vbs"'
FunctionEnd
