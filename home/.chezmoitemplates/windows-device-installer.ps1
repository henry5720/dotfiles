$script:DeviceEntryOwner = 'dotfiles/windows-device-entry'
$script:DeviceEntryAllowed = @('remote-access.exe','remote-access.json','device-access.exe','device-access.json','windows-mcp-hosts.exe','windows-mcp-hosts.json','device-entry-owned.json')

function Convert-DeviceEntryMap($Value) {
    if ($Value -is [Management.Automation.PSCustomObject]) {
        $map = @{}
        foreach ($p in $Value.PSObject.Properties) { $map[$p.Name] = Convert-DeviceEntryMap $p.Value }
        return $map
    }
    if ($Value -is [Array]) {
        $list = @()
        foreach ($item in $Value) { $list += ,(Convert-DeviceEntryMap $item) }
        return ,$list
    }
    return $Value
}
function Read-DeviceEntryJson($Path) {
    if ((Get-Item -LiteralPath $Path).Length -gt 1048576) { throw 'Native metadata is too large' }
    return Convert-DeviceEntryMap (Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json)
}
function Get-DeviceEntryHash($Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}
function Get-DeviceEntryTextHash([string]$Text) {
    $hash = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($Text)))).Replace('-','').ToLowerInvariant() }
    finally { $hash.Dispose() }
}
function Write-DeviceEntryJson($Path, $Value) {
    [IO.File]::WriteAllText($Path, ($Value | ConvertTo-Json -Depth 12 -Compress), (New-Object Text.UTF8Encoding $false))
}
function Resolve-DeviceEntryPath($Path, $Kind) {
    if ($Path -notmatch '^(?:[A-Za-z]:[\\/]|\\\\[^\\]+\\[^\\]+)' -or $Path.IndexOf([char]0) -ge 0) { throw 'Expected absolute Windows path' }
    if (-not (Test-Path -LiteralPath $Path -PathType $Kind)) { throw "Missing native entry prerequisite: $Kind" }
    return (Resolve-Path -LiteralPath $Path).ProviderPath
}
function Test-DeviceEntryPathList($List, $Directory) {
    $normalizedDirectory = [IO.Path]::GetFullPath([Environment]::ExpandEnvironmentVariables([string]$Directory)).TrimEnd('\')
    foreach ($part in ($List -split ';')) {
        if (-not $part.Trim()) { continue }
        try {
            $path = [IO.Path]::GetFullPath([Environment]::ExpandEnvironmentVariables($part.Trim().Trim('"'))).TrimEnd('\')
            if ($path -ieq $normalizedDirectory) { return $true }
        } catch { }
    }
    return $false
}
function Invoke-DeviceEntryCompiler($OutputPath) {
    if ($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSEdition -ne 'Desktop' -or
        $ExecutionContext.SessionState.LanguageMode -ne 'FullLanguage') {
        throw 'Native entry compiler requires Windows PowerShell 5.1 / FullLanguage / .NET Framework; no SDK is installed automatically'
    }
    if (-not $script:DeviceEntryCode) { throw 'Fixed repository CSharp source not supplied by installer' }
    # https://github.com/microsoft/referencesource/blob/main/System/compmod/system/codedom/compiler/Executor.cs
    # https://github.com/microsoft/referencesource/blob/main/System/services/monitoring/system/diagnosticts/Process.cs
    $runtime = [Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()
    $compiler = Join-Path $runtime 'csc.exe'
    $references = @('System.dll','System.Core.dll','System.Web.Extensions.dll') | ForEach-Object { Join-Path $runtime $_ }
    foreach ($path in @($OutputPath, $env:TEMP, $env:TMP, $compiler) + $references) {
        if (-not $path -or $path -match '[\x00-\x1f"<>|?*]' -or
            $path -notmatch '^(?:[A-Za-z]:[\\/]|\\\\[^\\]+\\[^\\]+)') {
            throw 'Unsafe or non-absolute native compiler path'
        }
    }
    if (-not [IO.Directory]::Exists($env:TEMP) -or -not [IO.Directory]::Exists($env:TMP) -or
        -not [IO.Directory]::Exists([IO.Path]::GetDirectoryName($OutputPath))) { throw 'Compiler directory prerequisite missing' }
    foreach ($path in @($compiler) + $references) {
        if (-not [IO.File]::Exists($path)) { throw 'Existing Framework compiler or reference missing; no SDK is installed automatically' }
    }
    if ([IO.File]::Exists($OutputPath)) { throw 'Compiler output already exists; refusing overwrite' }
    $scratch = Join-Path $env:TEMP ('device-entry-compile-' + [Guid]::NewGuid().ToString('N'))
    $process = $null
    $success = $false
    try {
        $null = [IO.Directory]::CreateDirectory($scratch)
        $sourceFile = Join-Path $scratch 'source.cs'
        $responseFile = Join-Path $scratch 'options.rsp'
        $utf8bom = New-Object Text.UTF8Encoding $true
        [IO.File]::WriteAllText($sourceFile, $script:DeviceEntryCode, $utf8bom)
        $arguments = @('/nologo','/target:exe','/debug-','/optimize+','/codepage:65001',('/out:"' + $OutputPath + '"'))
        foreach ($reference in $references) { $arguments += '/reference:"' + $reference + '"' }
        $arguments += '"' + $sourceFile + '"'
        [IO.File]::WriteAllText($responseFile, ($arguments -join "`r`n"), $utf8bom)
        $start = New-Object Diagnostics.ProcessStartInfo
        $start.FileName = $compiler
        $start.Arguments = '/noconfig /fullpaths /utf8output @"' + $responseFile + '"'
        $start.UseShellExecute = $false
        $start.CreateNoWindow = $true
        $start.RedirectStandardInput = $true
        $start.RedirectStandardOutput = $true
        $start.RedirectStandardError = $true
        $start.StandardOutputEncoding = New-Object Text.UTF8Encoding -ArgumentList $false,$true
        $start.StandardErrorEncoding = New-Object Text.UTF8Encoding -ArgumentList $false,$true
        $start.EnvironmentVariables['TEMP'] = $env:TEMP
        $start.EnvironmentVariables['TMP'] = $env:TMP
        $clock = [Diagnostics.Stopwatch]::StartNew()
        $process = [Diagnostics.Process]::Start($start)
        $process.StandardInput.Close()
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        $remaining = [int][Math]::Max(0L, 30000L - $clock.ElapsedMilliseconds)
        if (-not $process.WaitForExit($remaining)) { throw 'Native compiler timeout (30000ms total)' }
        $remaining = [int][Math]::Max(0L, 30000L - $clock.ElapsedMilliseconds)
        if (-not [Threading.Tasks.Task]::WaitAll([Threading.Tasks.Task[]]@($stdout,$stderr), $remaining)) {
            throw 'Native compiler stdio timeout (30000ms total)'
        }
        $diagnostic = $stdout.GetAwaiter().GetResult() + $stderr.GetAwaiter().GetResult()
        if ($process.ExitCode -ne 0) {
            $diagnostic = $diagnostic.Replace($scratch, '<compiler-temp>').Replace($OutputPath, '<output>').Replace($runtime, '<runtime>')
            if ($diagnostic.Length -gt 4096) { $diagnostic = $diagnostic.Substring(0,4096) }
            [Console]::Error.WriteLine('native compiler: ' + $diagnostic)
            throw ('Native compiler failed: exit=' + $process.ExitCode)
        }
        if (-not [IO.File]::Exists($OutputPath)) { throw 'Native compiler produced no executable' }
        $success = $true
    } finally {
        if ($process) {
            try {
                if (-not $process.HasExited) {
                    try { $process.Kill() }
                    catch { if (-not $process.WaitForExit(5000)) { throw } }
                    if (-not $process.WaitForExit(5000)) { throw 'Owned compiler cleanup timeout' }
                }
            } finally { $process.Dispose() }
        }
        if (-not $success -and [IO.File]::Exists($OutputPath)) { [IO.File]::Delete($OutputPath) }
        if ([IO.File]::Exists((Join-Path $scratch 'source.cs'))) { [IO.File]::Delete((Join-Path $scratch 'source.cs')) }
        if ([IO.File]::Exists((Join-Path $scratch 'options.rsp'))) { [IO.File]::Delete((Join-Path $scratch 'options.rsp')) }
        if ([IO.Directory]::Exists($scratch)) { [IO.Directory]::Delete($scratch) }
    }
}
function Invoke-DeviceEntryProbe($Executable, $Argument) {
    $start = New-Object Diagnostics.ProcessStartInfo
    $start.FileName = $Executable
    $start.Arguments = $Argument
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardInput = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.StandardOutputEncoding = New-Object Text.UTF8Encoding -ArgumentList $false,$true
    $start.StandardErrorEncoding = New-Object Text.UTF8Encoding -ArgumentList $false,$true
    $process = [Diagnostics.Process]::Start($start)
    try {
        $process.StandardInput.Close()
        $output = $process.StandardOutput.ReadToEndAsync()
        $errorOutput = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit(60000)) {
            $process.Kill()
            $null = $process.WaitForExit(10000)
            throw 'Native prerequisite probe timed out; no backend was requested'
        }
        $text = $output.GetAwaiter().GetResult()
        $null = $errorOutput.GetAwaiter().GetResult()
        if ($process.ExitCode -ne 0 -or -not $text) { throw ('Native prerequisite probe failed: exit=' + $process.ExitCode) }
        return $text
    } finally { $process.Dispose() }
}
function Publish-DeviceEntryFile {
    param($Source, $Target)
    if (Test-Path -LiteralPath $Target) {
        $backup = $Source + '.replaced-' + [Guid]::NewGuid().ToString('N')
        [IO.File]::Replace($Source, $Target, $backup)
    } else { [IO.File]::Move($Source, $Target) }
}
function Read-DeviceEntryOwner($Directory, [switch]$SkipFiles) {
    $path = Join-Path $Directory 'device-entry-owned.json'
    if (-not (Test-Path -LiteralPath $path)) {
        if ($SkipFiles) { return $null }
        foreach ($name in $script:DeviceEntryAllowed) {
            if (Test-Path -LiteralPath (Join-Path $Directory $name)) { throw 'Unowned native entry conflict; nothing overwritten' }
        }
        return $null
    }
    $owner = Read-DeviceEntryJson $path
    if ($owner.owner -cne $script:DeviceEntryOwner -or $owner.version -ne 1 -or $owner.gate_protocol -ne 1) {
        throw 'Unknown native entry manifest; nothing overwritten'
    }
    if ($owner.files -isnot [Collections.IDictionary] -or -not $owner.entries -or -not $owner.source -or -not $owner.request) { throw 'Incomplete owned manifest' }
    foreach ($entry in $owner.entries) {
        if ($entry -cnotin @('remote-access','device-access','windows-mcp-hosts') -or -not $owner.files.ContainsKey($entry + '.exe') -or -not $owner.files.ContainsKey($entry + '.json')) { throw 'Incomplete owned alias' }
    }
    foreach ($name in $owner.files.Keys) {
        if ($name -notin $script:DeviceEntryAllowed -or $name -eq 'device-entry-owned.json') { throw 'Unknown owned file name' }
        if ($owner.files[$name] -cnotmatch '^[0-9a-f]{64}$') { throw 'Invalid owned hash' }
        if (-not $SkipFiles) {
            $file = Join-Path $Directory $name
            if (-not (Test-Path -LiteralPath $file) -or (Get-DeviceEntryHash $file) -cne $owner.files[$name]) {
                throw 'Owned native entry changed or missing; refusing to replace unknown content'
            }
        }
    }
    foreach ($name in $script:DeviceEntryAllowed) {
        if (-not $SkipFiles -and $name -ne 'device-entry-owned.json' -and -not $owner.files.ContainsKey($name) -and
            (Test-Path -LiteralPath (Join-Path $Directory $name))) { throw 'Unowned alias conflict' }
    }
    return $owner
}
function Complete-DeviceEntryRecovery($Directory) {
    $journalPath = Join-Path $Directory 'device-entry-update.json'
    if (-not (Test-Path -LiteralPath $journalPath)) { return }
    $journal = Read-DeviceEntryJson $journalPath
    if ($journal.owner -cne $script:DeviceEntryOwner -or $journal.version -ne 1 -or
        $journal.recovery -cnotmatch '^device-entry-recovery-[0-9a-f]{32}$') { throw 'Unknown native update journal' }
    if ($journal.next -isnot [Collections.IDictionary] -or $journal.previous -isnot [Collections.IDictionary] -or
        -not $journal.next.ContainsKey('device-entry-owned.json') -or $journal.next.Count -ne $journal.previous.Count) { throw 'Incomplete recovery journal' }
    foreach ($name in $journal.next.Keys) {
        if ($name -notin $script:DeviceEntryAllowed -or -not $journal.previous.ContainsKey($name) -or
            $journal.next[$name] -cnotmatch '^[0-9a-f]{64}$' -or
            ($journal.previous[$name] -and $journal.previous[$name] -cnotmatch '^[0-9a-f]{64}$')) { throw 'Invalid recovery inventory' }
    }
    $recovery = Join-Path $Directory $journal.recovery
    if (-not (Test-Path -LiteralPath $recovery -PathType Container) -or
        ((Get-Item -LiteralPath $recovery).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unsafe recovery directory' }
    $committed = $true
    foreach ($name in $journal.next.Keys) {
        if ($name -notin $script:DeviceEntryAllowed) { throw 'Unknown recovery file' }
        $file = Join-Path $Directory $name
        if (-not (Test-Path -LiteralPath $file) -or (Get-DeviceEntryHash $file) -cne $journal.next[$name]) { $committed = $false }
    }
    if (-not $committed) {
        foreach ($name in $journal.next.Keys) {
            $target = Join-Path $Directory $name
            $current = if (Test-Path -LiteralPath $target) { Get-DeviceEntryHash $target } else { $null }
            $previous = $journal.previous[$name]
            if ($current -and $current -cne $journal.next[$name] -and $current -cne $previous) {
                throw 'Recovery found unknown content; journal/backups retained, no overwrite'
            }
            if ($previous) {
                $backup = Join-Path (Join-Path $recovery 'previous') $name
                if (-not (Test-Path -LiteralPath $backup) -or (Get-DeviceEntryHash $backup) -cne $previous) { throw 'Recovery backup missing or changed' }
                if ($current -cne $previous) {
                    $restore = Join-Path $recovery ('restore-' + $name)
                    Copy-Item -LiteralPath $backup -Destination $restore
                    if ($current) { [IO.File]::Replace($restore, $target, ($restore + '.displaced-' + [Guid]::NewGuid().ToString('N'))) } else { [IO.File]::Move($restore, $target) }
                }
            } elseif ($current) {
                [IO.File]::Delete($target)
            }
        }
    }
    foreach ($name in $journal.next.Keys) {
        $expected = if ($committed) { $journal.next[$name] } else { $journal.previous[$name] }
        $path = Join-Path $Directory $name
        if ($expected) {
            if (-not (Test-Path -LiteralPath $path) -or (Get-DeviceEntryHash $path) -cne $expected) { throw 'Recovery verification failed' }
        } elseif (Test-Path -LiteralPath $path) { throw 'Recovery could not remove own new file' }
    }
    Remove-Item -LiteralPath $journalPath
}
function Install-DeviceEntry {
    param([Parameter(Mandatory=$true)][string]$Uv,
          [string]$SourceRoot,
          [Parameter(Mandatory=$true)][string]$RegisteredPath,
          [string[]]$Entries)
    $ErrorActionPreference = 'Stop'
    if ($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSEdition -ne 'Desktop' -or
        $ExecutionContext.SessionState.LanguageMode -ne 'FullLanguage') { throw 'Requires WinPS5.1 / FullLanguage / existing .NET compiler; no policy bypass' }
    $directory = Resolve-DeviceEntryPath (Join-Path $env:LOCALAPPDATA 'Programs\skillshare') 'Container'
    $null = Resolve-DeviceEntryPath (Join-Path $directory 'skillshare.exe') 'Leaf'
    if (-not (Test-DeviceEntryPathList $RegisteredPath $directory)) { throw 'Skillshare directory is not registered on PATH; do not silently edit global PATH' }
    if (-not (Test-DeviceEntryPathList $env:PATH $directory)) { Write-Warning 'PATH is registered but this process is stale; restart the client yourself' }
    $uvPath = Resolve-DeviceEntryPath $Uv 'Leaf'
    if ([IO.Path]::GetFileName($uvPath) -ine 'uv.exe') { throw 'Expected resolved uv.exe, not a shell or another service' }
    $journalPath = Join-Path $directory 'device-entry-update.json'
    $old = Read-DeviceEntryOwner $directory -SkipFiles:(Test-Path -LiteralPath $journalPath)
    if (-not $SourceRoot) { $SourceRoot = if ($old) { $old.source } else { Join-Path $env:APPDATA 'skillshare' } }
    $sourcePath = Resolve-DeviceEntryPath $SourceRoot 'Container'
    $requirements = Resolve-DeviceEntryPath (Join-Path $sourcePath 'skills\remote-access\scripts\requirements-mcp.txt') 'Leaf'
    $hostsScript = Join-Path $sourcePath 'skills\windows-sop\scripts\windows-mcp-hosts'
    if (-not $Entries) {
        $Entries = @('remote-access','device-access')
        # agent-config without windows-sop keeps the two old entries; add windows-mcp-hosts only when present
        if (Test-Path -LiteralPath $hostsScript -PathType Leaf) { $Entries += 'windows-mcp-hosts' }
    }
    $Entries = @($Entries | Sort-Object -Unique)
    if ($Entries -contains 'device-access' -and $Entries -notcontains 'remote-access') { $Entries = @('remote-access') + $Entries }
    $Entries = @($Entries | Sort-Object -Unique)
    $skillOf = @{'remote-access'='remote-access'; 'device-access'='device-access'; 'windows-mcp-hosts'='windows-sop'}
    foreach ($entry in $Entries) {
        if ($entry -cnotin @($skillOf.Keys)) { throw 'Unsupported native entry' }
        $null = Resolve-DeviceEntryPath (Join-Path $sourcePath ('skills\' + $skillOf[$entry] + '\scripts\' + $entry)) 'Leaf'
    }
    $uvIdentity = Invoke-DeviceEntryProbe $uvPath '--version'
    if ($uvIdentity -notmatch '^uv ') { throw ('UV identity mismatch: ' + $uvIdentity) }
    if (-not $script:DeviceEntryCode) { throw 'Missing fixed repository CSharp source' }
    $codeHash = Get-DeviceEntryTextHash $script:DeviceEntryCode
    $request = [ordered]@{code=$codeHash; uv=$uvPath; source=$sourcePath; requirements=(Get-DeviceEntryHash $requirements); entries=$Entries}
    if ($Entries -contains 'windows-mcp-hosts') {
        $hostsRequirements = Resolve-DeviceEntryPath (Join-Path $sourcePath 'skills\windows-sop\scripts\requirements-mcp.txt') 'Leaf'
        $request['hosts_requirements'] = Get-DeviceEntryHash $hostsRequirements
    }
    $requestJson = $request | ConvertTo-Json -Depth 5 -Compress
    $requestHash = Get-DeviceEntryTextHash $requestJson
    $lockPath = Join-Path $directory 'device-entry-install.lock'
    $created = -not (Test-Path -LiteralPath $lockPath)
    $lock = [IO.File]::Open($lockPath, $(if ($created) {[IO.FileMode]::CreateNew} else {[IO.FileMode]::Open}), [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    $stage = $null
    try {
        if ($created) {
            $bytes = [Text.Encoding]::ASCII.GetBytes($script:DeviceEntryOwner)
            $lock.Write($bytes,0,$bytes.Length); $lock.Flush($true)
        } else {
            if ($lock.Length -ne $script:DeviceEntryOwner.Length) { throw 'Unknown installer lock; not changed' }
            $bytes = New-Object byte[] $lock.Length
            $null = $lock.Read($bytes,0,$bytes.Length)
            if ([Text.Encoding]::ASCII.GetString($bytes) -cne $script:DeviceEntryOwner) { throw 'Unknown installer lock; not changed' }
        }
        Complete-DeviceEntryRecovery $directory
        $old = Read-DeviceEntryOwner $directory
        if ($old -and $old.request -ceq $requestHash) {
            return [pscustomobject]@{status='unchanged'; recompiled=$false; entries=$Entries}
        }
        $stage = Join-Path ([IO.Path]::GetTempPath()) ('device-entry-stage-' + [Guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $stage | Out-Null
        $binary = Join-Path $stage 'native-entry-build.exe'
        $recompiled = $true
        if ($old -and $old.code -ceq $codeHash) {
            Copy-Item -LiteralPath (Join-Path $directory ($old.entries[0] + '.exe')) -Destination $binary
            $recompiled = $false
        } else { Invoke-DeviceEntryCompiler $binary }
        $files = @{}
        foreach ($entry in $Entries) {
            $exe = Join-Path $stage ($entry + '.exe')
            Copy-Item -LiteralPath $binary -Destination $exe
            $data = [ordered]@{version=1; uv=$uvPath; source=$sourcePath; entry=$entry; requirements_sha256=$request.requirements}
            $json = Join-Path $stage ($entry + '.json')
            Write-DeviceEntryJson $json $data
            $null = Invoke-DeviceEntryProbe $exe '--help'
            $files[$entry + '.exe'] = Get-DeviceEntryHash $exe
            $files[$entry + '.json'] = Get-DeviceEntryHash $json
        }
        if ($old) {
            foreach ($entry in $old.entries) {
                if ($entry -notin $Entries) { throw 'Refusing implicit removal of an existing alias' }
            }
        }
        $owner = [ordered]@{owner=$script:DeviceEntryOwner; version=1; gate_protocol=1; code=$codeHash; request=$requestHash; uv=$uvPath; source=$sourcePath; entries=$Entries; files=$files}
        Write-DeviceEntryJson (Join-Path $stage 'device-entry-owned.json') $owner
        $next = @{}
        foreach ($name in @($files.Keys) + @('device-entry-owned.json')) { $next[$name] = Get-DeviceEntryHash (Join-Path $stage $name) }
        $recoveryName = 'device-entry-recovery-' + [Guid]::NewGuid().ToString('N')
        $recovery = Join-Path $directory $recoveryName
        $previousDir = Join-Path $recovery 'previous'
        $nextDir = Join-Path $recovery 'next'
        New-Item -ItemType Directory -Path $previousDir,$nextDir | Out-Null
        $previous = @{}
        foreach ($name in $next.Keys) {
            $current = Join-Path $directory $name
            if (Test-Path -LiteralPath $current) {
                $previous[$name] = Get-DeviceEntryHash $current
                Copy-Item -LiteralPath $current -Destination (Join-Path $previousDir $name)
            } else { $previous[$name] = $null }
            Copy-Item -LiteralPath (Join-Path $stage $name) -Destination (Join-Path $nextDir $name)
        }
        $journal = [ordered]@{owner=$script:DeviceEntryOwner; version=1; recovery=$recoveryName; previous=$previous; next=$next}
        $journalTemp = Join-Path $recovery 'journal.json'
        Write-DeviceEntryJson $journalTemp $journal
        [IO.File]::Move($journalTemp, $journalPath)
        try {
            foreach ($name in @($files.Keys | Sort-Object) + @('device-entry-owned.json')) {
                if ($previous[$name] -cne $next[$name]) {
                    Publish-DeviceEntryFile (Join-Path $nextDir $name) (Join-Path $directory $name)
                }
            }
            Complete-DeviceEntryRecovery $directory
        } catch {
            $failure = $_
            Complete-DeviceEntryRecovery $directory
            throw $failure
        }
        return [pscustomobject]@{status='installed'; recompiled=$recompiled; code=$codeHash; entries=$Entries}
    } finally {
        if ($stage -and (Test-Path -LiteralPath $stage)) { Remove-Item -LiteralPath $stage -Recurse }
        $lock.Dispose()
    }
}
