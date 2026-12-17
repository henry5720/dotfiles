# 只解析 stdin 的 JSON 字串陣列，不執行受測腳本。
$ErrorActionPreference = 'Stop'
$codes = @([Console]::In.ReadToEnd() | ConvertFrom-Json)
$result = @()
foreach ($code in $codes) {
    $tokens = $null; $errors = $null
    $ast = [Management.Automation.Language.Parser]::ParseInput([string]$code, [ref]$tokens, [ref]$errors)
    if ($errors.Count -or $ast.BeginBlock -or $ast.ProcessBlock -or $ast.DynamicParamBlock) {
        $result += $false
        continue
    }
    $statements = @($ast.EndBlock.Statements)
    if (-not $statements.Count) { $result += $true; continue }
    $first = $statements[0]
    $valid = $first -is [Management.Automation.Language.AssignmentStatementAst] -and
        $first.Left -is [Management.Automation.Language.VariableExpressionAst] -and
        $first.Left.VariablePath.UserPath -ieq 'env:PSModulePath'
    $result += [bool]$valid
}
[Console]::Out.WriteLine((ConvertTo-Json -InputObject $result -Compress))
