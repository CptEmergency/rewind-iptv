$ErrorActionPreference = 'Stop'
$prefix = $env:REWIND_INSTALL_PREFIX
$release = $env:REWIND_INSTALL_RELEASE
if (-not $prefix -or -not $release) { throw 'Installer paths are missing.' }
$shell = New-Object -ComObject WScript.Shell
$locations = @(
    [Environment]::GetFolderPath('DesktopDirectory'),
    [Environment]::GetFolderPath('Programs')
)
foreach ($location in $locations) {
    if (-not $location) { throw 'Windows shortcut folder is unavailable.' }
    [IO.Directory]::CreateDirectory($location) | Out-Null
    $shortcut = $shell.CreateShortcut((Join-Path $location 'Rewind IPTV.lnk'))
    $shortcut.TargetPath = Join-Path $env:WINDIR 'System32\wscript.exe'
    $shortcut.Arguments = '"' + (Join-Path $prefix 'Start Rewind.vbs') + '"'
    $shortcut.WorkingDirectory = $prefix
    $shortcut.IconLocation = (Join-Path $release 'assets\rewind.ico') + ',0'
    $shortcut.Description = 'Rewind IPTV'
    $shortcut.Save()
}
