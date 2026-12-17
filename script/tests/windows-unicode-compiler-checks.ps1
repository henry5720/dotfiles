param([Parameter(Mandatory=$true)][string]$Uv,[Parameter(Mandatory=$true)][string]$SourceRoot)
$ErrorActionPreference='Stop'
$repo=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
. (Join-Path $repo 'home\.chezmoitemplates\windows-device-installer.ps1')
$fixedCode=Get-Content -LiteralPath (Join-Path $repo 'home\.chezmoitemplates\windows-device-launcher.cs') -Raw -Encoding UTF8
$script:DeviceEntryCode=$fixedCode
$realCompiler=(Get-Command Invoke-DeviceEntryCompiler).ScriptBlock
$program=Join-Path $env:LOCALAPPDATA 'Programs\skillshare'
$ownerPath=Join-Path $program 'device-entry-owned.json'
$ownerBytes=[IO.File]::ReadAllBytes($ownerPath)
$owner=Read-DeviceEntryJson $ownerPath
$entries=@($owner.entries)
function OutputSnapshot {
    $map=[ordered]@{}
    foreach($name in @($owner.files.Keys|Sort-Object)+@('device-entry-owned.json')) {$map[$name]=Get-DeviceEntryHash (Join-Path $program $name)}
    return $map|ConvertTo-Json -Compress
}
function ScratchSnapshot { return @([IO.Directory]::GetDirectories($env:TEMP,'device-entry-compile-*')|Sort-Object) -join ';' }
function RejectCompiler([scriptblock]$Call,[string]$Reason) {
    $failed=$false
    try{& $Call}catch{if($_.Exception.Message -notmatch $Reason){throw};$failed=$true}
    if(-not $failed){throw 'Expected compiler failure not reached'}
}
foreach($bad in @('relative.exe',('C:\bad" /out:injected.exe'),("C:\bad`r`n/target:library"),("C:\bad`0out.exe"))) {
    RejectCompiler {Invoke-DeviceEntryCompiler $bad} 'Unsafe or non-absolute'
}
Write-Output 'GREEN=COMPILER_REJECTS_RESPONSE_INJECTION_PATHS'
$baseline=OutputSnapshot
$beforeScratch=ScratchSnapshot
# 編譯僅測試用sleep compiler，正式C#與所有launcher檔不變。
$sleeper=Join-Path $env:TEMP 'owned-sleep-compiler.exe'
try {
    $script:DeviceEntryCode='using System; using System.IO; using System.Threading; class S { static void Main() { File.WriteAllText(Environment.GetEnvironmentVariable("NATIVE_SLEEP_PID"),System.Diagnostics.Process.GetCurrentProcess().Id.ToString()); Thread.Sleep(120000); } }'
    Invoke-DeviceEntryCompiler $sleeper
} finally {$script:DeviceEntryCode=$fixedCode}
$functionText=$realCompiler.ToString()
foreach($case in @('missing-compiler','syntax-error','timeout')) {
    try {
        $metadata=Read-DeviceEntryJson $ownerPath;$metadata.code='0'*64;$metadata.request='0'*64
        Write-DeviceEntryJson $ownerPath $metadata
        $old=OutputSnapshot
        if($case -eq 'missing-compiler') {
            $point='$runtime = [Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()'
            if(($functionText.Split(@($point),[StringSplitOptions]::None)).Count -ne 2){throw 'Missing compiler seam not unique'}
            $env:NATIVE_TEST_RUNTIME=Join-Path $env:TEMP 'missing-framework'
            Set-Item Function:Invoke-DeviceEntryCompiler -Value ([scriptblock]::Create($functionText.Replace($point,'$runtime = $env:NATIVE_TEST_RUNTIME')))
            $reason='Existing Framework compiler or reference missing'
        } elseif($case -eq 'syntax-error') {
            $script:DeviceEntryCode=$fixedCode+"`nTHIS IS INVALID CSHARP`n"
            $reason='Native compiler failed'
        } else {
            $pidFile=Join-Path $env:TEMP 'sleep-compiler.pid'
            $env:NATIVE_SLEEP_PID=$pidFile;$env:NATIVE_TEST_COMPILER=$sleeper
            $point='$start.FileName = $compiler'
            if(($functionText.Split(@($point),[StringSplitOptions]::None)).Count -ne 2){throw 'Timeout compiler seam not unique'}
            Set-Item Function:Invoke-DeviceEntryCompiler -Value ([scriptblock]::Create($functionText.Replace($point,'$start.FileName = $env:NATIVE_TEST_COMPILER')))
            $reason='Native compiler timeout'
        }
        RejectCompiler {Install-DeviceEntry -Uv $Uv -SourceRoot $SourceRoot -Entries $entries -RegisteredPath $program|Out-Null} $reason
        if((OutputSnapshot) -cne $old){throw 'Compiler failure changed owned old outputs'}
        if((ScratchSnapshot) -cne $beforeScratch){throw 'Compiler scratch was not cleaned'}
        if($case -eq 'timeout') {
            if(-not [IO.File]::Exists($pidFile)){throw 'Timed-out compiler did not run'}
            $processId=[int][IO.File]::ReadAllText($pidFile)
            $stillExists=$false
            try{$observed=[Diagnostics.Process]::GetProcessById($processId);$stillExists=-not $observed.HasExited;$observed.Dispose()}catch [ArgumentException]{}
            if($stillExists){throw 'Owned compiler still alive after timeout'}
            [IO.File]::Delete($pidFile)
        }
        Write-Output ('GREEN=REAL_SHARED_COMPILER_FAILURE_PRESERVES_OWNED_AND_CLEANS_'+$case)
    } finally {
        Set-Item Function:Invoke-DeviceEntryCompiler -Value $realCompiler
        $script:DeviceEntryCode=$fixedCode
        [IO.File]::WriteAllBytes($ownerPath,$ownerBytes)
    }
}
[IO.File]::Delete($sleeper)
if((OutputSnapshot) -cne $baseline){throw 'Owned outputs not restored'}
Write-Output 'GREEN=UNICODE_SHARED_COMPILER_NEGATIVE_CASES_COMPLETE'
