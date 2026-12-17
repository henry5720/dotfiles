param([Parameter(Mandatory=$true)][string]$Dotfiles,
      [Parameter(Mandatory=$true)][string]$Root)
# 只在隔離 TEMP 編譯固定 prototype，沒有安裝輸出或 policy 修改。
$ErrorActionPreference = 'Stop'
. (Join-Path $Dotfiles 'home\.chezmoitemplates\windows-device-installer.ps1')
$source = Join-Path $Dotfiles 'script\tests\native-job-limit-prototype.cs'
$script:DeviceEntryCode = Get-Content -LiteralPath $source -Raw -Encoding UTF8
$destination = Join-Path $Root 'job-limit-prototype'
New-Item -ItemType Directory -Path $destination | Out-Null
Invoke-DeviceEntryCompiler (Join-Path $destination 'prototype.exe')
@{source_sha256=(Get-DeviceEntryHash $source); powershell=$PSVersionTable.PSVersion.ToString(); clr=[Environment]::Version.ToString()} | ConvertTo-Json -Compress
