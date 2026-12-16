param([Parameter(Mandatory=$true)][string]$Dotfiles,[Parameter(Mandatory=$true)][string]$Root,[Parameter(Mandatory=$true)][string]$Git)
$ErrorActionPreference='Stop'
. (Join-Path $Dotfiles 'home\.chezmoitemplates\windows-device-installer.ps1')
$old = @(& $Git -C $Dotfiles show '9208f5c345d3b50dd0d7276542f9b4f067557af6:home/.chezmoitemplates/windows-device-launcher.cs') -join "`n"
$old += "`n"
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
foreach($case in @('red','candidate')) {
    $code=if($case -eq 'red'){$old}else{$current}
    if(($code.Split(@($point),[StringSplitOptions]::None)).Count -ne 2){throw 'Snapshot insertion point not unique'}
    $script:DeviceEntryCode=$code.Replace($point,($barrier+"`n"+$point))
    $dir=Join-Path $Root ('lifecycle-'+$case)
    New-Item -ItemType Directory -Path $dir|Out-Null
    Invoke-DeviceEntryCompiler (Join-Path $dir 'remote-access.exe')
    @{case=$case; source_sha256=(Get-DeviceEntryTextHash $code); inserted_point_count=1}|ConvertTo-Json -Compress
}
