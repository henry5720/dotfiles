param(
    [Parameter(Mandatory=$true)][string]$Uv,
    [Parameter(Mandatory=$true)][string]$SourceRoot,
    [Parameter(Mandatory=$true)][string]$Destination,
    [Parameter(Mandatory=$true)][string[]]$Entries
)
# 與正式 run_after 共用同一個 installer，只有註冊 PATH metadata 來自受控 fixture。
$ErrorActionPreference = 'Stop'
$Entries = @($Entries | ForEach-Object { $_ -split ',' })  # -File 模式的逗號清單可能只是一個字串
$expected = Join-Path $env:LOCALAPPDATA 'Programs\skillshare'
if ([IO.Path]::GetFullPath($Destination) -ine [IO.Path]::GetFullPath($expected)) { throw 'Fixture destination must match production program directory' }
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
. (Join-Path $repo 'home\.chezmoitemplates\windows-device-installer.ps1')
$script:DeviceEntryCode = Get-Content -LiteralPath (Join-Path $repo 'home\.chezmoitemplates\windows-device-launcher.cs') -Raw -Encoding UTF8
Install-DeviceEntry -Uv $Uv -SourceRoot $SourceRoot -Entries $Entries -RegisteredPath $env:PATH | ConvertTo-Json -Compress
