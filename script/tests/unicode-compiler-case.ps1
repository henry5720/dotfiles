param([Parameter(Mandatory=$true)][string]$Dotfiles,
      [Parameter(Mandatory=$true)][string]$CaseId,
      [Parameter(Mandatory=$true)][ValidateSet('baseline','codedom','direct')][string]$Method,
      [Parameter(Mandatory=$true)][string]$Uv,
      [Parameter(Mandatory=$true)][string]$SourceRoot)
# 一輪隔離診斷；不改 production。所有原始碼、rsp、output、stage 都留當前 TEMP。
$ErrorActionPreference='Stop'
. (Join-Path $Dotfiles 'home\.chezmoitemplates\windows-device-installer.ps1')
$fixed=Join-Path $Dotfiles 'home\.chezmoitemplates\windows-device-launcher.cs'
$script:DeviceEntryCode=Get-Content -LiteralPath $fixed -Raw -Encoding UTF8
$hash=Get-DeviceEntryHash $fixed
if($hash -cne '1441d53183ecbc0964eb1e2cb310b2d32bd833b5d5922cc8eb33af7e7e6d68f4'){throw 'Fixed CSharp source changed'}
$runtime=[Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()
$script:compiler=Join-Path $runtime 'csc.exe'
$root=$env:TEMP
if($env:TEMP -cne $env:TMP -or -not [IO.Directory]::Exists($root)){throw 'TEMP/TMP prerequisite failed'}
$output=Join-Path $root '入口 output.exe'
$result=[ordered]@{case=$CaseId; method=$Method; source_sha256=$hash; powershell=$PSVersionTable.PSVersion.ToString(); clr=[Environment]::Version.ToString(); compiler=$script:compiler; compiler_sha256=(Get-DeviceEntryHash $script:compiler); compiler_version=([Diagnostics.FileVersionInfo]::GetVersionInfo($script:compiler).FileVersion); temp=$root; tmp=$env:TMP; output=$output; result='FAIL'; native=@(); error_types=@(); help=$false; stdio_exit=$false; idempotent=$false; failed_compile_preserves_owned=$false}
function Invoke-DirectCompiler([string]$OutputPath) {
    $sourceFile=Join-Path $env:TEMP ('source-'+[Guid]::NewGuid().ToString('N')+'.cs')
    $response=Join-Path $env:TEMP ('options-'+[Guid]::NewGuid().ToString('N')+'.rsp')
    $utf8bom=New-Object Text.UTF8Encoding $true
    [IO.File]::WriteAllText($sourceFile,$script:DeviceEntryCode,$utf8bom)
    $options=@('/nologo','/target:exe','/codepage:65001',('/out:"'+$OutputPath+'"'))
    foreach($ref in @('System.dll','System.Core.dll','System.Web.Extensions.dll')) { $options+=('/reference:"'+(Join-Path $runtime $ref)+'"') }
    $options+=('"'+$sourceFile+'"')
    [IO.File]::WriteAllText($response,($options -join "`r`n"),$utf8bom)
    $start=New-Object Diagnostics.ProcessStartInfo
    $start.FileName=$script:compiler
    $start.Arguments='/noconfig /fullpaths /utf8output @"'+$response+'"'
    $start.UseShellExecute=$false; $start.CreateNoWindow=$true
    $start.RedirectStandardOutput=$true; $start.RedirectStandardError=$true
    $start.StandardOutputEncoding=New-Object Text.UTF8Encoding $false
    $start.StandardErrorEncoding=New-Object Text.UTF8Encoding $false
    # 同值明設子程序環境，Framework Process官方source會選CREATE_UNICODE_ENVIRONMENT；不是ASCII fallback。
    $start.EnvironmentVariables['TEMP']=$env:TEMP
    $start.EnvironmentVariables['TMP']=$env:TMP
    Write-Output ('COMPILER_INVOCATION='+(@{compiler=$script:compiler; arguments=$start.Arguments; response=$response; response_encoding='UTF8-BOM'; response_contents=$options; temp=$env:TEMP; tmp=$env:TMP; environment='same values; explicit Unicode block'}|ConvertTo-Json -Depth 4 -Compress)) | Out-Host
    $process=[Diagnostics.Process]::Start($start)
    try {
        $stdout=$process.StandardOutput.ReadToEndAsync();$stderr=$process.StandardError.ReadToEndAsync()
        if(-not $process.WaitForExit(30000)){$process.Kill();throw 'Compiler 30s bound exceeded'}
        $text=$stdout.GetAwaiter().GetResult();$errorText=$stderr.GetAwaiter().GetResult()
        Write-Output ('COMPILER_RETURN='+(@{exit=$process.ExitCode;stdout=$text;stderr=$errorText}|ConvertTo-Json -Compress)) | Out-Host
        if($process.ExitCode -ne 0 -or -not [IO.File]::Exists($OutputPath)){throw 'Direct compiler failed'}
    } finally {$process.Dispose()}
}
try {
    if($Method -eq 'baseline'){Invoke-DeviceEntryCompiler $output}
    elseif($Method -eq 'codedom'){
        $provider=New-Object Microsoft.CSharp.CSharpCodeProvider
        $parameters=New-Object CodeDom.Compiler.CompilerParameters
        $parameters.GenerateExecutable=$true;$parameters.GenerateInMemory=$false;$parameters.OutputAssembly=$output
        $parameters.TempFiles=New-Object CodeDom.Compiler.TempFileCollection -ArgumentList $root,$true
        foreach($ref in @('System.dll','System.Core.dll','System.Web.Extensions.dll')){$null=$parameters.ReferencedAssemblies.Add($ref)}
        Write-Output ('CODEDOM_TEMPFILES='+$parameters.TempFiles.TempDir) | Out-Host
        try {
            $compiled=$provider.CompileAssemblyFromSource($parameters,[string[]]@($script:DeviceEntryCode))
            if($compiled.NativeCompilerReturnValue -ne 0 -or $compiled.Errors.HasErrors){throw 'Explicit TempFiles CodeDom failed'}
        } finally {$provider.Dispose()}
    } else {Invoke-DirectCompiler $output}
    $result.result='PASS'
    $manifest=[ordered]@{version=1;uv=$Uv;source=$SourceRoot;entry='remote-access'}
    Write-DeviceEntryJson ([IO.Path]::ChangeExtension($output,'.json')) $manifest
    $help=Invoke-DeviceEntryProbe $output '--help'
    if(-not $help){throw 'Help empty'}
    $result.help=$true
    # 只替換隔離 source copy，finally恢復；stdout/stderr/exit不由compiler偷改。
    $entry=Join-Path $SourceRoot 'skills\remote-access\scripts\remote-access'
    $saved=[IO.File]::ReadAllBytes($entry)
    try {
        [IO.File]::WriteAllText($entry,"import sys,json`nprint(json.dumps({'argv':sys.argv[1:]}))`nprint('fixture-stderr',file=sys.stderr)`nsys.exit(int(sys.argv[1]))`n",(New-Object Text.UTF8Encoding $false))
        foreach($code in @(0,37)){
            $start=New-Object Diagnostics.ProcessStartInfo
            $start.FileName=$output;$start.Arguments=[string]$code;$start.UseShellExecute=$false;$start.CreateNoWindow=$true
            $start.RedirectStandardOutput=$true;$start.RedirectStandardError=$true
            $process=[Diagnostics.Process]::Start($start)
            try {
                $out=$process.StandardOutput.ReadToEndAsync();$err=$process.StandardError.ReadToEndAsync()
                if(-not $process.WaitForExit(30000)){$process.Kill();throw 'Entry timeout'}
                $value=$out.GetAwaiter().GetResult()|ConvertFrom-Json
                if($process.ExitCode -ne $code -or $value.argv[0] -cne [string]$code -or $err.GetAwaiter().GetResult().Trim() -cne 'fixture-stderr'){throw 'stdio/exit mismatch'}
            } finally {$process.Dispose()}
        }
        $result.stdio_exit=$true
    } finally {[IO.File]::WriteAllBytes($entry,$saved)}
    if($Method -eq 'direct'){
        # 同正式installer只在此child process注入已成功的compiler function，不改repo/helper。
        function Invoke-DeviceEntryCompiler($OutputPath){Invoke-DirectCompiler $OutputPath}
        $program=Join-Path $env:LOCALAPPDATA 'Programs\skillshare'
        $installed=Install-DeviceEntry -Uv $Uv -SourceRoot $SourceRoot -Entries @('remote-access') -RegisteredPath $program
        $owner=Join-Path $program 'device-entry-owned.json'
        $before=Get-DeviceEntryHash $owner
        $beforeExe=Get-DeviceEntryHash (Join-Path $program 'remote-access.exe')
        $again=Install-DeviceEntry -Uv $Uv -SourceRoot $SourceRoot -Entries @('remote-access') -RegisteredPath $program
        if($again.status -ne 'unchanged' -or $again.recompiled -or (Get-DeviceEntryHash $owner) -cne $before){throw 'Installer idempotence failed'}
        $result.idempotent=$true
        $script:DeviceEntryCode += "`nTHIS IS A COMPILE ERROR`n"
        $failed=$false
        try {$null=Install-DeviceEntry -Uv $Uv -SourceRoot $SourceRoot -Entries @('remote-access') -RegisteredPath $program} catch {$failed=$true}
        if(-not $failed -or (Get-DeviceEntryHash $owner) -cne $before -or (Get-DeviceEntryHash (Join-Path $program 'remote-access.exe')) -cne $beforeExe){throw 'Failed compiler changed owned version'}
        $result.failed_compile_preserves_owned=$true
    }
} catch {
    $result.result='FAIL'
    $errorObject=$_.Exception
    while($errorObject){$result.error_types+= $errorObject.GetType().FullName;if($errorObject -is [ComponentModel.Win32Exception]){$result.native+=$errorObject.NativeErrorCode};$errorObject=$errorObject.InnerException}
    $result.error=$_.Exception.Message
}
foreach($file in @(Get-ChildItem -LiteralPath $root -File | Where-Object {$_.Extension -in @('.cmdline','.out')})) {
    $bytes=[IO.File]::ReadAllBytes($file.FullName)
    $prefix=([BitConverter]::ToString($bytes[0..([Math]::Min(2,$bytes.Length-1))]))
    Write-Output ('CODEDOM_FILE='+(@{path=$file.FullName;first_bytes=$prefix;contents=[IO.File]::ReadAllText($file.FullName)}|ConvertTo-Json -Compress))
}
Write-Output ('UNICODE_COMPILER_CASE='+($result|ConvertTo-Json -Depth 6 -Compress))
# 矩陣容許記錄baseline失敗；總判定由Python收齊一輪後明列。
exit 0
