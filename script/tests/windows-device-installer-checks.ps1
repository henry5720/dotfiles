param(
    [Parameter(Mandatory=$true)][string]$Uv,
    [Parameter(Mandatory=$true)][string]$SourceRoot,
    [switch]$CrashPublish
)
# 測試只改隔離 source copy 與 TEMP/LOCALAPPDATA；不讀登錄 PATH 或私人服務。
$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
. (Join-Path $repo 'home\.chezmoitemplates\windows-device-installer.ps1')
$script:DeviceEntryCode = Get-Content -LiteralPath (Join-Path $repo 'home\.chezmoitemplates\windows-device-launcher.cs') -Raw -Encoding UTF8
$directory = Join-Path $env:LOCALAPPDATA 'Programs\skillshare'
$ownerPath = Join-Path $directory 'device-entry-owned.json'
$owner = Read-DeviceEntryJson $ownerPath
$Entries = @($owner.entries)
$script:argsInstall = @{Uv=$Uv; SourceRoot=$SourceRoot; RegisteredPath=$env:PATH}
$requirements = Join-Path $SourceRoot 'skills\windows-sop\scripts\requirements-mcp.txt'
$originalRequirements = [IO.File]::ReadAllBytes($requirements)
function Snapshot([switch]$Times) {
    $result = [ordered]@{}
    foreach ($name in @($owner.files.Keys | Sort-Object) + @('device-entry-owned.json')) {
        $path = Join-Path $directory $name
        $result[$name] = if ($Times) { (Get-DeviceEntryHash $path) + ':' + (Get-Item -LiteralPath $path).LastWriteTimeUtc.Ticks } else { Get-DeviceEntryHash $path }
    }
    return ($result | ConvertTo-Json -Compress)
}
function Reject([scriptblock]$Call, [string]$Reason = '.') {
    $failed = $false
    try { $null = & $Call } catch {
        if ($_.Exception.Message -notmatch $Reason) { throw ('Wrong rejection reason: ' + $_.Exception.Message) }
        $failed = $true; Write-Host ('EXPECTED_REJECTION=' + $_.Exception.Message)
    }
    if (-not $failed) { throw 'Expected explicit installer failure' }
}
function Assert-Guard {
    foreach ($entry in $Entries) {
        $start = New-Object Diagnostics.ProcessStartInfo
        $start.FileName = Join-Path $directory ($entry + '.exe')
        $start.Arguments = '--help'
        $start.UseShellExecute = $false
        $start.CreateNoWindow = $true
        $start.RedirectStandardOutput = $true
        $start.RedirectStandardError = $true
        $process = [Diagnostics.Process]::Start($start)
        try {
            if (-not $process.WaitForExit(5000)) { $process.Kill(); throw 'Pending alias did not stop promptly' }
            $observed = $process.StandardOutput.ReadToEnd()
            if ($process.ExitCode -ne 75 -or $observed -ne '') { throw ('Alias pending probe: exit=' + $process.ExitCode + '; stdout=' + $observed) }
            if ($process.StandardError.ReadToEnd() -notmatch 'update pending') { throw 'Pending diagnostic missing' }
        } finally { $process.Dispose() }
    }
}
$script:realPublisher = (Get-Command Publish-DeviceEntryFile).ScriptBlock
$script:publishCount = 0
if ($CrashPublish) {
    [IO.File]::AppendAllText($requirements, "`n", (New-Object Text.UTF8Encoding $false))
    function Publish-DeviceEntryFile($Source, $Target) {
        $script:publishCount++
        if ($script:publishCount -eq 2) { Assert-Guard; [Environment]::Exit(71) }
        & $script:realPublisher $Source $Target
    }
    Install-DeviceEntry @script:argsInstall | Out-Null
    throw 'Crash injection was not reached'
}
$baseline = Snapshot
$times = Snapshot -Times
$again = Install-DeviceEntry @script:argsInstall
if ($again.status -ne 'unchanged' -or $again.recompiled -or (Snapshot -Times) -cne $times) { throw 'Idempotence rewrote or recompiled output' }
Write-Output 'GREEN=SHARED_INSTALLER_IDEMPOTENT_HASH_AND_MTIME'
Reject { Install-DeviceEntry -Uv ($Uv + '.missing') -SourceRoot $SourceRoot -RegisteredPath $env:PATH }
Reject { Install-DeviceEntry -Uv $Uv -SourceRoot ($SourceRoot + '-missing') -RegisteredPath $env:PATH }
Reject { Install-DeviceEntry -Uv $Uv -SourceRoot $SourceRoot -RegisteredPath 'C:\not-the-program-directory' }
Move-Item -LiteralPath $requirements -Destination ($requirements + '.hold')
try { Reject { Install-DeviceEntry @script:argsInstall } }
finally { Move-Item -LiteralPath ($requirements + '.hold') -Destination $requirements }
$entryPath = Join-Path $SourceRoot 'skills\windows-sop\scripts\windows-mcp-hosts'
Move-Item -LiteralPath $entryPath -Destination ($entryPath + '.hold')
try { Reject { Install-DeviceEntry @script:argsInstall } }
finally { Move-Item -LiteralPath ($entryPath + '.hold') -Destination $entryPath }
if ((Snapshot) -cne $baseline) { throw 'Missing prerequisite changed installed files' }
Write-Output 'GREEN=MISSING_UV_SOURCE_ENTRY_REQUIREMENTS_REGISTERED_PATH_PRESERVE_OLD'
$actualLocal = $env:LOCALAPPDATA
try {
    $env:LOCALAPPDATA = Join-Path $env:TEMP ('native-missing-skillshare-' + [Guid]::NewGuid().ToString('N'))
    $missingDirectory = Join-Path $env:LOCALAPPDATA 'Programs\skillshare'
    Reject { Install-DeviceEntry -Uv $Uv -SourceRoot $SourceRoot -RegisteredPath $missingDirectory }
    if (Test-Path -LiteralPath $missingDirectory) { throw 'Missing program directory was silently created' }
    New-Item -ItemType Directory -Path $missingDirectory | Out-Null
    Reject { Install-DeviceEntry -Uv $Uv -SourceRoot $SourceRoot -RegisteredPath $missingDirectory }
    if (@(Get-ChildItem -LiteralPath $missingDirectory).Count) { throw 'Missing skillshare.exe changed outputs' }
    Write-Output 'GREEN=MISSING_SKILLSHARE_DIRECTORY_EXE_FAIL_BEFORE_OUTPUT'
    foreach ($conflict in @('windows-mcp-hosts.exe','windows-mcp-hosts.json','device-entry-owned.json')) {
        $env:LOCALAPPDATA = Join-Path $env:TEMP ('native-conflict-' + [Guid]::NewGuid().ToString('N'))
        $case = Join-Path $env:LOCALAPPDATA 'Programs\skillshare'
        New-Item -ItemType Directory -Path $case | Out-Null
        Copy-Item -LiteralPath (Join-Path $directory 'skillshare.exe') -Destination (Join-Path $case 'skillshare.exe')
        $unknown = Join-Path $case $conflict
        [IO.File]::WriteAllText($unknown, '{"owner":"someone-else","keep":true}')
        $before = Get-DeviceEntryHash $unknown
        Reject { Install-DeviceEntry -Uv $Uv -SourceRoot $SourceRoot -RegisteredPath $case } -Reason 'Unowned|Unknown'
        if ((Get-DeviceEntryHash $unknown) -cne $before -or @(Get-ChildItem -LiteralPath $case).Count -ne 2) { throw 'Unknown file was changed' }
    }
} finally { $env:LOCALAPPDATA = $actualLocal }
Write-Output 'GREEN=UNOWNED_EXE_JSON_MANIFEST_NOT_OVERWRITTEN'
# 模擬舊code fingerprint需要重編，compiler是唯一替身；沒有編譯任意新source或模擬AppLocker放行。
$originalOwner = [IO.File]::ReadAllBytes($ownerPath)
$realCompiler = (Get-Command Invoke-DeviceEntryCompiler).ScriptBlock
$script:compilerCalled = $false
try {
    $oldMetadata = Read-DeviceEntryJson $ownerPath
    $oldMetadata.code = ('0' * 64)
    $oldMetadata.request = ('0' * 64)
    Write-DeviceEntryJson $ownerPath $oldMetadata
    $previous = Snapshot
    function Invoke-DeviceEntryCompiler($OutputPath) { $script:compilerCalled = $true; throw 'Fixture compiler dependency failure' }
    Reject { Install-DeviceEntry @script:argsInstall }
    if (-not $script:compilerCalled -or (Snapshot) -cne $previous) { throw 'Compiler failure was not reached or changed previous output' }
} finally {
    Set-Item -Path Function:Invoke-DeviceEntryCompiler -Value $realCompiler
    [IO.File]::WriteAllBytes($ownerPath, $originalOwner)
}
Write-Output 'GREEN=COMPILER_FAILURE_PRESERVES_PREVIOUS_OWNED'
# 舊版裝了三個入口（agent-config #210 移除兩個）：更新要清掉舊的兩組；中途失敗要整組還原，不能卡住。
$legacyFiles = @('device-access.exe','device-access.json','remote-access.exe','remote-access.json')
$legacyOwner = Read-DeviceEntryJson $ownerPath
foreach ($name in $legacyFiles) {
    $path = Join-Path $directory $name
    Copy-Item -LiteralPath (Join-Path $directory ('windows-mcp-hosts' + [IO.Path]::GetExtension($name))) -Destination $path
    $legacyOwner.files[$name] = Get-DeviceEntryHash $path
}
$legacyOwner.entries = @('device-access','remote-access','windows-mcp-hosts')
$legacyOwner.request = ('0' * 64)
Write-DeviceEntryJson $ownerPath $legacyOwner
$legacyOwnerHash = Get-DeviceEntryHash $ownerPath
$script:retiredBeforePublish = $false
try {
    function Publish-DeviceEntryFile($Source, $Target) {
        $script:retiredBeforePublish = -not (Test-Path -LiteralPath (Join-Path $directory 'remote-access.exe'))
        throw 'Fixture publication failure during retirement'
    }
    Reject { Install-DeviceEntry @script:argsInstall } -Reason 'during retirement'
} finally { Set-Item -Path Function:Publish-DeviceEntryFile -Value $script:realPublisher }
if (-not $script:retiredBeforePublish -or (Get-DeviceEntryHash $ownerPath) -cne $legacyOwnerHash -or
    (Test-Path (Join-Path $directory 'device-entry-update.json'))) { throw 'Retirement failure did not roll back' }
foreach ($name in $legacyFiles) {
    if ((Get-DeviceEntryHash (Join-Path $directory $name)) -cne $legacyOwner.files[$name]) { throw 'Retired file not restored' }
}
$migrated = Install-DeviceEntry @script:argsInstall
if ($migrated.status -ne 'installed') { throw 'Old three-entry manifest was not migrated' }
foreach ($name in $legacyFiles) { if (Test-Path -LiteralPath (Join-Path $directory $name)) { throw ('Retired file remains: ' + $name) } }
$migratedOwner = Read-DeviceEntryJson $ownerPath
if (@($migratedOwner.entries).Count -ne 1 -or $migratedOwner.entries[0] -cne 'windows-mcp-hosts' -or $migratedOwner.files.Count -ne 2) { throw 'Migrated manifest still lists retired entries' }
if ((Install-DeviceEntry @script:argsInstall).status -ne 'unchanged') { throw 'Migration is not idempotent' }
[IO.File]::WriteAllBytes($ownerPath, $originalOwner)
if ((Snapshot) -cne $baseline) { throw 'Migration changed the current entry' }
Write-Output 'GREEN=THREE_ENTRY_MANIFEST_MIGRATES_TO_ONE_WITH_ROLLBACK'
$script:guardVerified = $false
try {
    [IO.File]::AppendAllText($requirements, "`n", (New-Object Text.UTF8Encoding $false))
    function Publish-DeviceEntryFile($Source, $Target) {
        $script:publishCount++
        if ($script:publishCount -eq 2) { Assert-Guard; $script:guardVerified = $true; throw 'Fixture second publication failure' }
        & $script:realPublisher $Source $Target
    }
    Reject { Install-DeviceEntry @script:argsInstall }
    if (-not $script:guardVerified -or (Snapshot) -cne $baseline -or (Test-Path (Join-Path $directory 'device-entry-update.json'))) {
        throw ('Publication rollback assertion: guard=' + $script:guardVerified + '; calls=' + $script:publishCount + '; same=' + ((Snapshot) -ceq $baseline) + '; journal=' + (Test-Path (Join-Path $directory 'device-entry-update.json')))
    }
} finally {
    Set-Item -Path Function:Publish-DeviceEntryFile -Value $script:realPublisher
    [IO.File]::WriteAllBytes($requirements, $originalRequirements)
}
foreach ($entry in $Entries) {
    $help = @(& (Join-Path $directory ($entry + '.exe')) --help)
    if ($LASTEXITCODE -ne 0 -or -not $help.Count) { throw 'Old alias no longer usable after rejected updates' }
}
Write-Output 'GREEN=PUBLICATION_FAILURE_PAIR_GATE_AND_ROLLBACK_OLD_USABLE'
