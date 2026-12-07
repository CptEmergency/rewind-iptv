# Downloads the pinned runtime into this extracted folder, then runs the
# existing per-user installer. No global Python or administrator access needed.
param([string]$InstallDirectory = '')

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Set-StrictMode -Version Latest
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Assert-Hash([string]$Path, [string]$Expected) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Missing setup file: $Path" }
    $actual = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
    if ($actual -ne $Expected) { throw "File verification failed: $Path" }
}

function Get-VerifiedPackage($Item, [string]$Cache) {
    $path = Join-Path $Cache $Item.filename
    if (Test-Path -LiteralPath $path) {
        if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $Item.sha256) {
            Remove-Item -LiteralPath $path -Force
        }
    }
    if (-not (Test-Path -LiteralPath $path)) {
        Write-Host ('Downloading ' + $Item.filename + ' ...')
        $partial = $path + '.part'
        try {
            Invoke-WebRequest -Uri $Item.url -OutFile $partial -UseBasicParsing -TimeoutSec 300
            Assert-Hash $partial $Item.sha256
            Move-Item -LiteralPath $partial -Destination $path -Force
        } finally {
            if (Test-Path -LiteralPath $partial) { Remove-Item -LiteralPath $partial -Force }
        }
    }
    Assert-Hash $path $Item.sha256
    return $path
}

function Expand-VerifiedPackage([string]$Archive, [string]$Destination, [string]$Prefix = '', [bool]$SkipDevelopmentFiles = $false) {
    $base = [IO.Path]::GetFullPath($Destination).TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
    [IO.Directory]::CreateDirectory($base) | Out-Null
    $zip = [IO.Compression.ZipFile]::OpenRead($Archive)
    try {
        foreach ($entry in $zip.Entries) {
            if (-not $entry.FullName.StartsWith($Prefix, [StringComparison]::Ordinal)) { continue }
            $relative = $entry.FullName.Substring($Prefix.Length)
            if (-not $relative -or $relative.EndsWith('/')) { continue }
            # Exclude unused linker objects before extraction to avoid long
            # Windows paths. Match the offline bundle's runtime contents.
            if ($SkipDevelopmentFiles -and [IO.Path]::GetExtension($relative) -in @('.obj', '.lib', '.pdb')) { continue }
            $target = [IO.Path]::GetFullPath((Join-Path $base $relative))
            if (-not $target.StartsWith($base, [StringComparison]::OrdinalIgnoreCase)) {
                throw 'Invalid path in a runtime package.'
            }
            [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target)) | Out-Null
            $inputStream = $entry.Open()
            try {
                $outputStream = [IO.File]::Create($target)
                try { $inputStream.CopyTo($outputStream) } finally { $outputStream.Dispose() }
            } finally { $inputStream.Dispose() }
        }
    } finally { $zip.Dispose() }
}

function New-SourceManifest([string]$Source, [string]$Runtime, $Lock) {
    # GitHub's Code > Download ZIP contains source and the package lock, but
    # has no prebuilt bundle manifest. Archive hashes already verify the
    # runtime; record the exact source and unpacked runtime being installed.
    $sourceBase = [IO.Path]::GetFullPath($Source).TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
    $runtimeBase = [IO.Path]::GetFullPath($Runtime).TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
    $hashes = [ordered]@{}
    $required = @('windows-bootstrap.py', 'windows-shortcuts.ps1', 'README-WINDOWS.txt',
                  'LICENSE', 'requirements.txt', 'requirements-windows.txt',
                  'windows-runtime-lock.json', 'Start Rewind.cmd', 'Start Rewind.vbs',
                  'Install Rewind.cmd', 'windows-online-setup.ps1')
    foreach ($name in $required) {
        $file = Join-Path $Source $name
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Extract the entire source ZIP. Missing: $name" }
        $hashes[$name] = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    foreach ($directory in @('rewind', 'assets')) {
        $folder = Join-Path $Source $directory
        if (-not (Test-Path -LiteralPath $folder -PathType Container)) { throw "Missing source folder: $directory" }
        foreach ($file in Get-ChildItem -LiteralPath $folder -File) {
            if ($file.Extension -notin @('.py', '.svg', '.ico', '.mp4')) { continue }
            $name = $file.FullName.Substring($sourceBase.Length).Replace('\', '/')
            $hashes[$name] = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        }
    }
    foreach ($file in Get-ChildItem -LiteralPath $Runtime -Recurse -File) {
        $name = 'runtime/' + $file.FullName.Substring($runtimeBase.Length).Replace('\', '/')
        $hashes[$name] = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    return [pscustomobject]@{platform = 'Windows x64'; packages = $Lock; sha256 = [pscustomobject]$hashes}
}

$stage = $null
try {
    if (-not [Environment]::Is64BitOperatingSystem -or
        $env:PROCESSOR_ARCHITECTURE -eq 'ARM64' -or $env:PROCESSOR_ARCHITEW6432 -eq 'ARM64') {
        throw 'This version needs a 64-bit Intel or AMD Windows PC.'
    }
    $root = $PSScriptRoot
    $lock = Get-Content -LiteralPath (Join-Path $root 'windows-runtime-lock.json') -Raw | ConvertFrom-Json
    $manifestPath = Join-Path $root 'bundle-manifest.json'
    $manifest = $null
    if (Test-Path -LiteralPath $manifestPath) {
        $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    }
    $cache = Join-Path $root '.setup-downloads'
    [IO.Directory]::CreateDirectory($cache) | Out-Null
    $stage = Join-Path $root ('.setup-runtime-' + [Guid]::NewGuid().ToString('N'))
    [IO.Directory]::CreateDirectory($stage) | Out-Null
    Write-Host 'Preparing Rewind IPTV. Keep this window open until installation completes.'
    $pythonPackage = Get-VerifiedPackage $lock.python $cache
    Expand-VerifiedPackage $pythonPackage $stage 'tools/'
    foreach ($wheel in $lock.wheels) {
        $package = Get-VerifiedPackage $wheel $cache
        Expand-VerifiedPackage $package (Join-Path $stage 'Lib/site-packages') '' $true
    }
    $versionParts = $lock.python.version.Split('.')
    $pthName = 'python' + $versionParts[0] + $versionParts[1] + '._pth'
    [IO.File]::WriteAllText((Join-Path $stage $pthName), ".`nLib`nDLLs`nLib/site-packages`nimport site`n", [Text.Encoding]::ASCII)
    if ($null -eq $manifest) {
        Write-Host 'Preparing the source ZIP for installation ...'
        $manifest = New-SourceManifest $root $stage $lock
        $json = $manifest | ConvertTo-Json -Depth 12
        [IO.File]::WriteAllText($manifestPath, $json, (New-Object Text.UTF8Encoding($false)))
    }
    Write-Host 'Verifying the application and runtime files ...'
    foreach ($entry in $manifest.sha256.PSObject.Properties) {
        if ($entry.Name.StartsWith('runtime/')) {
            $target = Join-Path $stage $entry.Name.Substring(8)
        } else {
            $target = Join-Path $root $entry.Name
        }
        Assert-Hash $target $entry.Value
    }
    $python = Join-Path $stage 'python.exe'
    & $python -I -c "from PySide6 import QtWidgets, QtMultimedia, QtSvg; import ssl, sqlite3; from zoneinfo import ZoneInfo; ZoneInfo('Europe/London')"
    if ($LASTEXITCODE -ne 0) { throw 'The downloaded runtime could not load its Windows libraries.' }
    $runtime = Join-Path $root 'runtime'
    $backup = $null
    if (Test-Path -LiteralPath $runtime) {
        $backup = Join-Path $root ('.previous-runtime-' + [Guid]::NewGuid().ToString('N'))
        Move-Item -LiteralPath $runtime -Destination $backup
    }
    try {
        Move-Item -LiteralPath $stage -Destination $runtime
        $stage = $null
    } catch {
        if ($backup) { Move-Item -LiteralPath $backup -Destination $runtime }
        throw
    }
    if ($backup) { Remove-Item -LiteralPath $backup -Recurse -Force }
    $installArguments = @('--install')
    if ($InstallDirectory) { $installArguments += @('--install-dir', $InstallDirectory) }
    & (Join-Path $runtime 'python.exe') (Join-Path $root 'windows-bootstrap.py') @installArguments
    if ($LASTEXITCODE -ne 0) { throw 'The per-user installation did not complete. Check the message above.' }
    Write-Host ''
    Write-Host 'Installation complete. Open Rewind IPTV from your Desktop or Start menu.' -ForegroundColor Green
    exit 0
} catch {
    Write-Host ''
    Write-Host ('Setup failed: ' + $_.Exception.Message) -ForegroundColor Red
    Write-Host 'Your installed app and saved login are still available. Check your internet connection, close Rewind and run setup again.'
    exit 1
} finally {
    if ($stage -and (Test-Path -LiteralPath $stage)) { Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue }
}
