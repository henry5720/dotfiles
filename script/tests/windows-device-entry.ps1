param([Parameter(Mandatory=$true)][string]$Source, [Parameter(Mandatory=$true)][string]$Dotfiles, [switch]$CompilerMatrixOnly, [switch]$JobLimitPrototypeOnly, [switch]$LifecycleRegressionOnly, [switch]$UnicodeCompilerProbeOnly)
# 只在 TEMP 下載官方 standalone 工具；不呼叫 installer、不改 PATH 登錄檔或日常設定。
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:RUNNER_TEMP ('device-entry-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $root | Out-Null
foreach ($name in @('HOME','USERPROFILE')) { Set-Item "Env:$name" (Join-Path $root 'home 空白') }
$env:TEMP = Join-Path $root 'temp 雪 空白'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Path $env:TEMP | Out-Null
$env:APPDATA = Join-Path $root 'AppData 空白\Roaming'
$env:LOCALAPPDATA = Join-Path $root 'AppData 空白\Local'
$env:XDG_CONFIG_HOME = Join-Path $root 'xdg config'
$env:XDG_DATA_HOME = Join-Path $root 'xdg data'
$env:XDG_STATE_HOME = Join-Path $root 'xdg state'
$env:XDG_CACHE_HOME = Join-Path $root 'xdg cache'
$env:UV_CACHE_DIR = Join-Path $root 'uv cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $root 'uv python'
$env:UV_PYTHON_INSTALL_REGISTRY = '0'
$env:UV_TOOL_DIR = Join-Path $root 'uv tools'
$env:UV_TOOL_BIN_DIR = Join-Path $root 'uv bin'
$env:UV_NO_CONFIG = 'true'
$env:UV_PYTHON_PREFERENCE = 'only-managed'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
foreach ($path in @($env:HOME,$env:APPDATA,$env:LOCALAPPDATA,$env:XDG_CONFIG_HOME,$env:XDG_DATA_HOME,$env:XDG_STATE_HOME,$env:XDG_CACHE_HOME)) {
    New-Item -ItemType Directory -Force -Path $path | Out-Null
}
function Get-Tool($Name, $Url, $Hash, $Exe) {
    $zip = Join-Path $root ($Name + '.zip')
    Invoke-WebRequest $Url -OutFile $zip
    if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLowerInvariant() -cne $Hash) { throw "Checksum mismatch: $Name" }
    $toolsRoot = Join-Path $root '工具 空白'
    if (-not (Test-Path -LiteralPath $toolsRoot)) { New-Item -ItemType Directory -Path $toolsRoot | Out-Null }
    $dir = Join-Path $toolsRoot $Name
    Expand-Archive $zip -DestinationPath $dir
    $files = @(Get-ChildItem -LiteralPath $dir -Recurse -Filter $Exe)
    if ($files.Count -ne 1) { throw "Expected exactly one $Exe" }
    Write-Output "verified $Name sha256=$Hash" | Out-Host
    return $files[0].FullName
}
# Digest 來源：各 tag 的 GitHub release asset digest（不是浮動 latest）。
$oc = Get-Tool 'opencode-2.5.1' 'https://github.com/anomalyco/opencode/releases/download/v2.5.1/opencode-windows-x64.zip' '0072544b2a8bc9c8abbd866c7989bf41e70e8ff003b077acec8edbe63e7fe430' 'opencode.exe'
$ss = Get-Tool 'skillshare-0.38.6' 'https://github.com/runkids/skillshare/releases/download/v0.38.6/skillshare_0.38.6_windows_amd64.zip' '63af5fc4a937d6ffef7da68b43f17d4bc72280a28c55a85fa5e7bebcaa93d27a' 'skillshare.exe'
$uv = Get-Tool 'uv-0.13.16' 'https://github.com/astral-sh/uv/releases/download/0.13.16/uv-x86_64-pc-windows-msvc.zip' '340717c4fb84fe07e4ffe8fa44c2108626992f7a0c8607dfe780ff7cb915c351' 'uv.exe'
$mise = Get-Tool 'mise-2026.12.10' 'https://github.com/jdx/mise/releases/download/v2026.12.10/mise-v2026.12.10-windows-x64.zip' '90b88ee8a472536d1c13b41060e951d966923f3cc11490c5a5fa49326aa62e00' 'mise.exe'
$cm = Get-Tool 'chezmoi-2.74.0' 'https://github.com/twpayne/chezmoi/releases/download/v2.74.0/chezmoi_2.74.0_windows_amd64.zip' '13dee2831d371c6ce2ac30fc9ae1aad4f70c68e7d44700f6129fe4b244ee7a95' 'chezmoi.exe'
& $uv python install --no-registry 3.12.12
if ($LASTEXITCODE -ne 0) { throw 'Isolated Python install failed' }
$env:UV_PYTHON_DOWNLOADS = 'never'
$req = Join-Path $Source 'skills\remote-access\scripts\requirements-mcp.txt'
if (-not (Test-Path -LiteralPath $req)) { throw 'Candidate has no source requirements; do not use the old base SHA' }
$gitExe = @(Get-Command git.exe -CommandType Application -ErrorAction Stop)[0].Source
if ($LifecycleRegressionOnly -or (-not $CompilerMatrixOnly -and -not $JobLimitPrototypeOnly -and -not $UnicodeCompilerProbeOnly)) {
    $old = Join-Path $root 'lifecycle-old-fixed.cs'
    Invoke-WebRequest 'https://raw.githubusercontent.com/henry5720/dotfiles/9208f5c345d3b50dd0d7276542f9b4f067557af6/home/.chezmoitemplates/windows-device-launcher.cs' -OutFile $old
    if ((Get-FileHash $old -Algorithm SHA256).Hash.ToLowerInvariant() -cne 'af2efcc097fa94748331a3df621b4cd448d1ee719b24a9f88ff391e1d0682603') { throw 'Fixed regression source digest mismatch' }
}
$phaseArgs = @()
if ($CompilerMatrixOnly) { $phaseArgs += '--compiler-matrix-only' }
if ($JobLimitPrototypeOnly) { $phaseArgs += '--job-limit-prototype-only' }
if ($LifecycleRegressionOnly) { $phaseArgs += '--lifecycle-regression-only' }
if ($UnicodeCompilerProbeOnly) { $phaseArgs += '--unicode-compiler-probe-only' }
& $uv run --quiet --no-project --python '>=3.11' --with-requirements $req python -B (Join-Path $Dotfiles 'script\tests\windows_device_entry_fixture.py') --source $Source --dotfiles $Dotfiles --root $root --uv $uv --opencode $oc --skillshare $ss --chezmoi $cm --mise $mise --git $gitExe @phaseArgs
exit $LASTEXITCODE
