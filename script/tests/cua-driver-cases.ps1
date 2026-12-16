# 測試只跑暫存 fixture；外部 I/O 用假函式，不下載、不啟動 Driver。
param([string]$Rendered, [string]$Case, [string]$Root)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
$TestHome = Join-Path $Root 'home'
$env:LOCALAPPDATA = Join-Path $Root 'local'
if ($Case -eq 'path-spelling') { $env:LOCALAPPDATA = Join-Path $env:LOCALAPPDATA '.' }
New-Item -ItemType Directory -Force $TestHome, $env:LOCALAPPDATA | Out-Null
$managed = Join-Path $env:LOCALAPPDATA 'Programs\Cua\dotfiles-driver'
$package = Join-Path $managed 'releases\0.73.7-windows-x86_64'
$official = Join-Path $env:LOCALAPPDATA 'Programs\Cua\cua-driver\bin\cua-driver.exe'
$pointer = Join-Path $managed 'current.json'
$script:downloads = 0
$script:signatures = 0
$script:versions = 0
$script:officialVersions = 0
$names = @('cua-cursor-theme.exe', 'cua-driver-uia.exe', 'cua-driver.exe', 'cua_driver_abi.h', 'cua_driver_node_runtime.node', 'cua_driver_sdk.dll', 'LICENSE', 'THIRD_PARTY_NOTICES.md')
function New-FixturePackage([string]$path) {
    New-Item -ItemType Directory -Force $path | Out-Null
    foreach ($name in $names) { [IO.File]::WriteAllText((Join-Path $path $name), 'fixture') }
}
if ($Case -eq 'official' -or $Case -eq 'official-broken') {
    New-Item -ItemType Directory -Force (Split-Path $official) | Out-Null
    [IO.File]::WriteAllText($official, 'official-preserved')
}
if ($Case -eq 'directory-only') { New-Item -ItemType Directory -Force (Split-Path $official) | Out-Null }
if ($Case -eq 'installed' -or $Case -eq 'installed-corrupt') {
    New-FixturePackage $package
    if ($Case -eq 'installed-corrupt') { Remove-Item (Join-Path $package 'cua-driver-uia.exe') }
}
# 每個失敗案例都帶舊版與指標，確認失敗不會切換或移除它。
New-Item -ItemType Directory -Force $managed | Out-Null
$old = '{"version":"0.70.0","arch":"x86_64"}'
[IO.File]::WriteAllText($pointer, $old)
if ($Case -eq 'fresh') { Remove-Item -LiteralPath $pointer }
$oldExe = Join-Path $managed 'releases\0.70.0-windows-x86_64\cua-driver.exe'
New-Item -ItemType Directory -Force (Split-Path $oldExe) | Out-Null
[IO.File]::WriteAllText($oldExe, 'old-driver')
$text = [IO.File]::ReadAllText($Rendered) -replace '\$HOME\b', '$TestHome'
# 保留真實控制流程，只把 process exit 換成回到測試；函式定義後才替換外部 I/O。
$parts = $text -split '(?m)^try \{\r?\n    \$official =', 2
if ($parts.Count -ne 2) { throw 'Cannot locate installer entry point' }
. ([scriptblock]::Create($parts[0]))
function Test-JunctionBlocked([string]$exe) { return $Case -eq 'junction-blocked' }
function Invoke-WebRequest {
    param($Uri, $OutFile, [switch]$UseBasicParsing, $ErrorAction)
    $script:downloads++
    if ($Case -eq 'download-fails') { throw 'fixture installer download failed' }
    [IO.File]::WriteAllText($OutFile, 'fixture-zip')
}
function Get-FileHash {
    param($LiteralPath, $Algorithm, $ErrorAction)
    $hash = 'd8a984cfad3207abab60fdf80e14b9aeefb81f7676d6f71941611efa264abf7c'
    if ($Case -eq 'bad-hash') { $hash = 'bad' }
    return [pscustomobject]@{ Hash = $hash }
}
function Expand-Archive {
    param($LiteralPath, $DestinationPath, $ErrorAction)
    if ($Case -eq 'extract-fails') { throw 'fixture extraction failed' }
    $dir = Join-Path $DestinationPath 'cua-driver-rs-0.73.7-windows-x86_64'
    New-FixturePackage $dir
    if ($Case -eq 'missing-exe') { Remove-Item (Join-Path $dir 'cua-driver-uia.exe') }
    if ($Case -eq 'nested-package') {
        New-Item -ItemType Directory (Join-Path $dir 'nested') | Out-Null
        Move-Item (Join-Path $dir 'cua-driver.exe') (Join-Path $dir 'nested')
    }
    if ($Case -eq 'directory-as-file') {
        Remove-Item (Join-Path $dir 'LICENSE')
        New-Item -ItemType Directory (Join-Path $dir 'LICENSE') | Out-Null
    }
}
function Get-AuthenticodeSignature {
    param($LiteralPath, $ErrorAction)
    $script:signatures++
    $certificate = [pscustomobject]@{ Publisher = 'Cua AI, Inc.' }
    if ($Case -eq 'wrong-signer') { $certificate.Publisher = 'Unrelated signer' }
    $certificate | Add-Member ScriptMethod GetNameInfo { param($kind, $issuer) return $this.Publisher }
    $status = 'Valid'
    if ($Case -eq 'bad-signature') { $status = 'HashMismatch' }
    return [pscustomobject]@{ Status = $status; SignerCertificate = $certificate }
}
function Get-CuaDriverVersion([string]$exe) {
    if ($exe -eq $official) {
        $script:officialVersions++
        if ($Case -eq 'official-broken') { throw 'official executable is not runnable' }
    } else {
        if ($script:signatures -lt 3) { throw 'Version called before signature checks' }
        $script:versions++
    }
    if ($Case -eq 'version-fails') { throw 'fixture executable failure' }
    if ($Case -eq 'wrong-version') { return 'cua-driver 0.73.6' }
    return 'cua-driver 0.73.7'
}
$body = 'try {' + "`n" + '    $official =' + $parts[1]
$body = $body -replace '(?m)^exit 0\s*$', ''
. ([scriptblock]::Create($body))
if ($Case -eq 'repeat') { . ([scriptblock]::Create($body)) }
$success = @('fresh', 'missing', 'directory-only', 'installed', 'repeat', 'path-spelling') -contains $Case
$summary = Join-Path $TestHome '.local\state\dotfiles\install-failed'
$retry = Join-Path $TestHome '.local\state\dotfiles\retry\install-cua-driver'
if ($success) {
    $active = [IO.File]::ReadAllText($pointer) | ConvertFrom-Json
    if ($active.version -ne '0.73.7' -or $active.arch -ne 'x86_64') { throw 'Not published' }
    if (-not (Test-Path -LiteralPath (Join-Path $package 'cua-driver.exe'))) { throw 'Missing installed executable' }
    if ((Test-Path $summary) -or (Test-Path $retry)) { throw 'Unexpected failure summary' }
    $wanted = 1
    if ($Case -eq 'installed') { $wanted = 0 }
    if ($script:downloads -ne $wanted) { throw 'Wrong download count' }
} elseif ($Case -eq 'official') {
    if ($script:downloads -ne 0 -or $script:officialVersions -ne 1 -or (Test-Path $summary)) { throw 'Official installation was not skipped' }
    if ([IO.File]::ReadAllText($official) -ne 'official-preserved') { throw 'Official installation changed' }
} else {
    if (-not (Test-Path $summary) -or -not (Test-Path $retry)) { throw 'Missing failure summary/retry' }
    if ((($Case -eq 'junction-blocked') -or ($Case -eq 'official-broken')) -and $script:downloads -ne 0) { throw 'Unexpected reinstall of existing official Driver' }
}
if (-not $success -and [IO.File]::ReadAllText($pointer) -ne $old) { throw 'Old pointer changed' }
if (-not $success -and $Case -ne 'installed-corrupt' -and (Test-Path -LiteralPath $package)) {
    throw 'Unverified package was published'
}
if (@('bad-hash', 'missing-exe', 'nested-package', 'directory-as-file', 'bad-signature', 'wrong-signer') -contains $Case) {
    if ($script:versions -ne 0) { throw 'Unverified package was executed' }
}
if ([IO.File]::ReadAllText($oldExe) -ne 'old-driver') { throw 'Old release changed' }
if (@(Get-ChildItem $managed -Filter '.stage-*').Count -ne 0) { throw 'Staging directory leaked' }
Write-Host "PASS $Case powershell=$($PSVersionTable.PSVersion) downloads=$script:downloads signatures=$script:signatures versions=$script:versions"
