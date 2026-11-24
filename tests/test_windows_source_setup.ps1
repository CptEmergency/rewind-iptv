# Run with pwsh -NoProfile -File tests/test_windows_source_setup.ps1.
# Exercises manifest generation for a GitHub source ZIP without running setup.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$sourceRoot = Split-Path $PSScriptRoot -Parent
$tokens = $null
$parseErrors = $null
$ast = [Management.Automation.Language.Parser]::ParseFile((Join-Path $sourceRoot 'windows-online-setup.ps1'), [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw ($parseErrors | Out-String) }
foreach ($function in $ast.FindAll({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst]}, $true)) {
    . ([scriptblock]::Create($function.Extent.Text))
}
$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('rewind-source-setup-' + [Guid]::NewGuid().ToString('N'))
$source = Join-Path $testRoot "GitHub source & spaces"
$runtime = Join-Path $testRoot 'staged runtime'
try {
    [IO.Directory]::CreateDirectory($source) | Out-Null
    [IO.Directory]::CreateDirectory($runtime) | Out-Null
    foreach ($name in @('windows-bootstrap.py', 'windows-shortcuts.ps1', 'README-WINDOWS.txt',
                       'LICENSE', 'requirements.txt', 'requirements-windows.txt',
                       'windows-runtime-lock.json', 'Start Rewind.cmd', 'Start Rewind.vbs',
                       'Install Rewind.cmd', 'windows-online-setup.ps1')) {
        Copy-Item -LiteralPath (Join-Path $sourceRoot $name) -Destination (Join-Path $source $name)
    }
    foreach ($name in @('rewind', 'assets')) {
        [IO.Directory]::CreateDirectory((Join-Path $source $name)) | Out-Null
        foreach ($file in Get-ChildItem -LiteralPath (Join-Path $sourceRoot $name) -File) {
            if ($file.Extension -in @('.py', '.svg', '.ico', '.mp4')) {
                Copy-Item -LiteralPath $file.FullName -Destination (Join-Path (Join-Path $source $name) $file.Name)
            }
        }
    }
    [IO.File]::WriteAllText((Join-Path $source 'source.json'), 'DO-NOT-COLLECT-ACCOUNT-DETAILS')
    [IO.File]::WriteAllText((Join-Path $runtime 'python.exe'), 'runtime test fixture')
    $lock = Get-Content -LiteralPath (Join-Path $source 'windows-runtime-lock.json') -Raw | ConvertFrom-Json
    if (Test-Path -LiteralPath (Join-Path $source 'bundle-manifest.json')) { throw 'Test source should have no manifest.' }
    $manifest = New-SourceManifest $source $runtime $lock
    $serialized = $manifest | ConvertTo-Json -Depth 12
    $restored = $serialized | ConvertFrom-Json
    $names = @($restored.sha256.PSObject.Properties.Name)
    foreach ($required in @('rewind/app.py', 'assets/rewind.svg', 'assets/demo.mp4', 'runtime/python.exe')) {
        if ($required -notin $names) { throw "Missing installed file: $required" }
    }
    if ('source.json' -in $names -or $serialized.Contains('DO-NOT-COLLECT-ACCOUNT-DETAILS')) {
        throw 'Saved account details must not enter the manifest.'
    }
    foreach ($entry in $restored.sha256.PSObject.Properties) {
        if ($entry.Name.StartsWith('runtime/')) { $file = Join-Path $runtime $entry.Name.Substring(8) }
        else { $file = Join-Path $source $entry.Name }
        Assert-Hash $file $entry.Value
    }
    $originalHash = $restored.sha256.'runtime/python.exe'
    [IO.File]::WriteAllText((Join-Path $runtime 'python.exe'), 'changed runtime')
    $rejected = $false
    try { Assert-Hash (Join-Path $runtime 'python.exe') $originalHash } catch { $rejected = $true }
    if (-not $rejected) { throw 'Corrupted runtime was accepted.' }
    Remove-Item -LiteralPath (Join-Path $source 'windows-bootstrap.py')
    $rejected = $false
    try { New-SourceManifest $source $runtime $lock | Out-Null } catch { $rejected = $true }
    if (-not $rejected) { throw 'Incomplete source ZIP was accepted.' }
    Write-Host "PASS: source ZIP without a manifest, serialization, $($names.Count) file hashes, account exclusion, corruption and incomplete-ZIP handling."
} finally {
    if (Test-Path -LiteralPath $testRoot) { Remove-Item -LiteralPath $testRoot -Recurse -Force }
}
