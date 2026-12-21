# 只記公開 source 身分與layout，不輸出 config、環境或憑證。
param([Parameter(Mandatory=$true)][string]$Output)
$ErrorActionPreference = 'Stop'
$source = Join-Path $env:APPDATA 'skillshare'
function Read-GitValue([string[]]$Arguments) {
    $value = @(& git -C $source @Arguments)
    if ($LASTEXITCODE -ne 0 -or $value.Count -ne 1) { throw 'Cannot read installed source metadata' }
    return $value[0].Trim()
}
$sha = Read-GitValue @('rev-parse','HEAD')
$tree = Read-GitValue @('rev-parse','HEAD^{tree}')
$remote = Read-GitValue @('remote','get-url','origin')
if ($sha -cnotmatch '^[0-9a-f]{40}$' -or $tree -cnotmatch '^[0-9a-f]{40}$') { throw 'Invalid installed source identity' }
if ($remote -cne 'https://github.com/henry5720/agent-config.git') { throw 'Source remote is not the expected public repository' }
$files = @('skills/remote-access/scripts/remote-access','skills/device-access/scripts/device-access','skills/remote-access/scripts/requirements-mcp.txt','skills/windows-sop/scripts/windows-mcp-hosts','skills/windows-sop/scripts/requirements-mcp.txt')
foreach ($file in $files) {
    if (-not (Test-Path -LiteralPath (Join-Path $source $file) -PathType Leaf)) { throw ('Missing public source prerequisite: '+$file) }
}
$metadata = [ordered]@{producer=$env:GITHUB_SHA; consumer=$sha; tree=$tree; remote=$remote; required_files=$files}
$json = $metadata | ConvertTo-Json -Depth 4 -Compress
[IO.File]::WriteAllText($Output,$json,(New-Object Text.UTF8Encoding $false))
Write-Output ('INSTALLED_SOURCE_METADATA='+$json)
foreach ($expected in @($env:EXPECTED_CONSUMER_SHA,$env:EXPECTED_CONSUMER_TREE)) {
    if ($expected -cnotmatch '^[0-9a-f]{40}$') { throw 'Expected fixed consumer SHA/tree is required' }
}
if ($sha -cne $env:EXPECTED_CONSUMER_SHA -or $tree -cne $env:EXPECTED_CONSUMER_TREE) { throw 'Installed source drifted from fixed release identity; see metadata artifact' }
