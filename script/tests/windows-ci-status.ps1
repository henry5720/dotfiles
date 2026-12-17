# CI 只豁免兩個已知 always-run 的精確 target；未知/onchange pending 一律留下。
function Get-UnexpectedWindowsPending {
    param([string[]]$Lines)
    foreach ($line in $Lines) {
        if ($line -cmatch '^ R \.chezmoiscripts[\\/](?:zy-device-entry|zz-install-failed-summary)\.ps1\s*$') { continue }
        if ($line.Trim()) { $line }
    }
}
