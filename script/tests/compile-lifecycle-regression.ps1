param([Parameter(Mandatory=$true)][string]$Dotfiles,[Parameter(Mandatory=$true)][string]$Root,[Parameter(Mandatory=$true)][string]$Git)
$ErrorActionPreference='Stop'
. (Join-Path $Dotfiles 'home\.chezmoitemplates\windows-device-installer.ps1')
$old = Get-Content -LiteralPath (Join-Path $Root 'lifecycle-old-fixed.cs') -Raw -Encoding UTF8
if ((Get-DeviceEntryTextHash $old) -cne 'af2efcc097fa94748331a3df621b4cd448d1ee719b24a9f88ff391e1d0682603') { throw 'Regression fixed red source hash mismatch' }
$current=Get-Content -LiteralPath (Join-Path $Dotfiles 'home\.chezmoitemplates\windows-device-launcher.cs') -Raw -Encoding UTF8
$point='                int count = Marshal.ReadInt32(buffer, 4);'
$barrier=@'
                // 只注入 TEMP regression binary；production source 沒有此 hook。
                string token=Environment.GetEnvironmentVariable("LIFECYCLE_BARRIER");
                if(token!=null) {
                    using(var snapshot=System.Threading.EventWaitHandle.OpenExisting(token+"snapshot"))
                    using(var resume=System.Threading.EventWaitHandle.OpenExisting(token+"resume")) {
                        snapshot.Set();
                        if(!resume.WaitOne(10000)) throw new TimeoutException("regression barrier");
                    }
                }
'@
foreach($case in @('candidate','signaled','timeout','waitfailed')) {
    $code=if($case -eq 'red'){$old}else{$current}
    if(($code.Split(@($point),[StringSplitOptions]::None)).Count -ne 2){throw 'Snapshot insertion point not unique'}
    $before='                if (!QueryInformationJobObject(handle, 3, buffer, 65536, IntPtr.Zero))'
    if(($code.Split(@($before),[StringSplitOptions]::None)).Count -ne 2){throw 'Prequery insertion not unique'}
    $prepare='                using(var prepare=System.Threading.EventWaitHandle.OpenExisting(Environment.GetEnvironmentVariable("LIFECYCLE_BARRIER")+"prepare")) using(var prepared=System.Threading.EventWaitHandle.OpenExisting(Environment.GetEnvironmentVariable("LIFECYCLE_BARRIER")+"prepared")) { prepare.Set(); if(!prepared.WaitOne(10000)) throw new TimeoutException("regression prepare"); }'
    $compileCode=$code
    if ((Get-DeviceEntryTextHash $current) -cne '018722ff7f10fc30dfbdfee559465b4c1a46c40e6b023457946809dbedcab015') {throw 'Candidate fixed hash drift'}
    $code=$current
    $compileCode=$current
    if($case -ne 'candidate') {
        $compileCode=Get-Content -LiteralPath (Join-Path $Root 'lifecycle-branch-instrumented.cs') -Raw -Encoding UTF8
    }
    $script:DeviceEntryCode=$compileCode.Replace($before,($prepare+"`n"+$before)).Replace($point,($barrier+"`n"+$point))
    $catchPoint='            // 不把可能含使用者參數的 exception message 印進協定 stdout。'
    if(($code.Split(@($catchPoint),[StringSplitOptions]::None)).Count -ne 2){throw 'Diagnostic insertion not unique'}
    $script:DeviceEntryCode=$script:DeviceEntryCode.Replace($catchPoint, '            Console.Error.WriteLine("REGRESSION_DIAGNOSTIC=" + error.ToString());')
    $dir=Join-Path $Root ('lifecycle-'+$case)
    New-Item -ItemType Directory -Path $dir|Out-Null
    if($case -in @('timeout','waitfailed')) {
        Copy-Item -LiteralPath (Join-Path $Root 'lifecycle-signaled\windows-mcp-hosts.exe') -Destination (Join-Path $dir 'windows-mcp-hosts.exe')
    } else { Invoke-DeviceEntryCompiler (Join-Path $dir 'windows-mcp-hosts.exe') }
    @{case=$case; source_sha256=(Get-DeviceEntryTextHash $code); inserted_point_count=1}|ConvertTo-Json -Compress
}
