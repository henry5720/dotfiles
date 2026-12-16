param(
    [Parameter(Mandatory=$true)][string]$Uv,
    [Parameter(Mandatory=$true)][string]$SourceRoot,
    [Parameter(Mandatory=$true)][string]$Destination,
    [Parameter(Mandatory=$true)][string[]]$Entries
)
# 只編譯本 checkout 的固定 C#；路徑進 JSON 資料，不插進可執行程式碼。
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSEdition -ne 'Desktop') {
    throw 'Requires standard Windows PowerShell 5.1 / .NET Framework compiler'
}
function Resolve-Absolute($Path, $Kind) {
    if ($Path -notmatch '^(?:[A-Za-z]:[\\/]|\\\\[^\\]+\\[^\\]+)' -or $Path.IndexOf([char]0) -ge 0) {
        throw 'Expected an absolute Windows path'
    }
    if (-not (Test-Path -LiteralPath $Path -PathType $Kind)) { throw "Missing $Kind" }
    return (Resolve-Path -LiteralPath $Path).ProviderPath
}
$uvPath = Resolve-Absolute $Uv 'Leaf'
if ([IO.Path]::GetExtension($uvPath) -ine '.exe') { throw 'Expected uv.exe' }
$sourcePath = Resolve-Absolute $SourceRoot 'Container'
$requirements = Resolve-Absolute (Join-Path $sourcePath 'skills\remote-access\scripts\requirements-mcp.txt') 'Leaf'
if ($Entries -contains 'device-access' -and $Entries -notcontains 'remote-access') {
    $Entries = @('remote-access') + $Entries
}
foreach ($entry in $Entries) {
    if ($entry -notin @('remote-access','device-access')) { throw 'Unsupported entry name' }
    $null = Resolve-Absolute (Join-Path $sourcePath "skills\$entry\scripts\$entry") 'Leaf'
}
if (-not [IO.Path]::IsPathRooted($Destination)) { throw 'Destination must be absolute' }
$dest = [IO.Path]::GetFullPath($Destination)
New-Item -ItemType Directory -Force -Path $dest | Out-Null
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$fixedSource = Join-Path $repo 'home\.chezmoitemplates\windows-device-launcher.cs'
$code = Get-Content -LiteralPath $fixedSource -Raw -Encoding UTF8
$sourceHash = (Get-FileHash -LiteralPath $fixedSource -Algorithm SHA256).Hash.ToLowerInvariant()
$binary = Join-Path $dest 'native-entry-build.exe'
if (Test-Path -LiteralPath $binary) { throw 'Compile destination already exists' }
Add-Type -TypeDefinition $code -ReferencedAssemblies @('System.dll','System.Core.dll','System.Web.Extensions.dll') -OutputAssembly $binary -OutputType ConsoleApplication
if (-not (Test-Path -LiteralPath $binary -PathType Leaf)) { throw 'Compiler did not produce launcher' }
foreach ($entry in $Entries) {
    Copy-Item -LiteralPath $binary -Destination (Join-Path $dest ($entry + '.exe'))
    $data = [ordered]@{version=1; uv=$uvPath; source=$sourcePath; entry=$entry}
    [IO.File]::WriteAllText((Join-Path $dest ($entry + '.json')), ($data | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding $false))
}
Remove-Item -LiteralPath $binary
[ordered]@{compiler='WinPS5.1 Add-Type'; source_sha256=$sourceHash; powershell=$PSVersionTable.PSVersion.ToString(); clr=[Environment]::Version.ToString(); entries=$Entries; requirements=$requirements} | ConvertTo-Json -Compress
