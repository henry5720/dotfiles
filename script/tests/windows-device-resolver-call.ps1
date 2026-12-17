param([Parameter(Mandatory=$true)][string]$RenderedScript)
# 只注入讀取隔離 metadata 檔的 reader；不存取 host registry，不把它稱為實機證據。
$ErrorActionPreference = 'Stop'
Set-Variable -Name HOME -Value $env:USERPROFILE -Force
$before = $env:PATH
$reader = { [IO.File]::ReadAllText($env:NATIVE_REGISTERED_PATH_FILE, [Text.Encoding]::UTF8) }
& $RenderedScript -ReadRegisteredPath $reader
if ($LASTEXITCODE -ne 0) { throw 'Rendered installer returned nonzero' }
if ($env:PATH -cne $before) { throw 'Rendered resolver changed caller process PATH' }
