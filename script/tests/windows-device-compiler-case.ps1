param([Parameter(Mandatory=$true)][string]$Dotfiles,
      [Parameter(Mandatory=$true)][string]$Output,
      [Parameter(Mandatory=$true)][string]$CaseId)
# 矩陣每格只呼叫正式共享 compiler；不更動自己或父程序的 TEMP/TMP。
$ErrorActionPreference = 'Stop'
. (Join-Path $Dotfiles 'home\.chezmoitemplates\windows-device-installer.ps1')
$source = Join-Path $Dotfiles 'home\.chezmoitemplates\windows-device-launcher.cs'
$script:DeviceEntryCode = Get-Content -LiteralPath $source -Raw -Encoding UTF8
$runtime = [Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()
$compiler = Join-Path $runtime 'csc.exe'
$result = [ordered]@{
    case=$CaseId; phase='precondition'; result='FAIL'; exit=2
    producer=$env:DOTFILES_SHA
    source_sha256=(Get-DeviceEntryHash $source)
    powershell=$PSVersionTable.PSVersion.ToString()
    clr=[Environment]::Version.ToString()
    compiler='csc.exe'; compiler_file_version=([Diagnostics.FileVersionInfo]::GetVersionInfo($compiler).FileVersion)
    compiler_sha256=(Get-DeviceEntryHash $compiler)
    temp_tmp_equal=($env:TEMP -ceq $env:TMP)
    directory_exists=([IO.Directory]::Exists($env:TEMP))
    path_utf16_length=$env:TEMP.Length
    path_utf8_bytes=([Text.Encoding]::UTF8.GetByteCount($env:TEMP))
    writable=$false; acl_sha256=$null; error_types=@(); native_codes=@(); hresults=@()
}
$probe = Join-Path $env:TEMP ('writable-' + [Guid]::NewGuid().ToString('N'))
try {
    if (-not $result.temp_tmp_equal -or -not $result.directory_exists) { throw 'Compiler case TEMP precondition mismatch' }
    [IO.File]::WriteAllText($probe, 'fixture')
    [IO.File]::Delete($probe)
    $result.writable = $true
    $result.acl_sha256 = Get-DeviceEntryTextHash ((Get-Acl -LiteralPath $env:TEMP).Sddl)
    $result.phase = 'shared-compiler'
    Invoke-DeviceEntryCompiler $Output
    $result.result = 'PASS'
    $result.exit = 0
} catch {
    $errorObject = $_.Exception
    while ($errorObject) {
        $result.error_types += $errorObject.GetType().FullName
        $result.hresults += $errorObject.HResult
        if ($errorObject -is [ComponentModel.Win32Exception]) { $result.native_codes += $errorObject.NativeErrorCode }
        $errorObject = $errorObject.InnerException
    }
    if ($result.phase -eq 'shared-compiler') { $result.exit = 1 }
} finally {
    if (Test-Path -LiteralPath $probe) { Remove-Item -LiteralPath $probe }
    if (Test-Path -LiteralPath $Output) { Remove-Item -LiteralPath $Output }
}
$json = $result | ConvertTo-Json -Depth 5 -Compress
$json = [regex]::Replace($json, '[^\x00-\x7f]', { param($m) '\u' + ([int][char]$m.Value).ToString('x4') })
[Console]::Out.WriteLine($json)
exit $result.exit
