"""專用真 PowerShell AST guard；通用 discover 不收，缺 runtime exit 2。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from test_windows import WindowsDeployTest, ROOT, SCRIPTS, WINDOWS_FULL


class WindowsModuleGuardRuntimeTest(WindowsDeployTest):
    # entry 明選兩個方法，不執行繼承的其他通用測試。
    def module_guards(self, codes):
        shell = os.environ.get('POWERSHELL_TEST_EXE') or shutil.which('pwsh') or shutil.which('powershell')
        self.assertTrue(shell)
        result = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-File',
                                 str(ROOT / 'script/tests/ps1_module_guard.ps1')],
                                input=json.dumps(codes), text=True, encoding='utf-8',
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_module_guard_ast_param_and_no_param_positive_negative(self):
        guard = "$env:PSModulePath = 'fixture'"
        cases = [guard, '# comment\n' + guard, 'param([string]$Name)\n' + guard,
                 "param([scriptblock]$Read = { 'data' })\n" + guard,
                 "param([string]$Name)\nWrite-Output 'bad'\n" + guard,
                 "Write-Output 'bad'\n" + guard, 'param(\n' + guard,
                 "begin { Write-Output 'bad' } end { " + guard + ' }']
        self.assertEqual(self.module_guards(cases), [True, True, True, True, False, False, False, False])

    def test_windows_ps1_scripts_drop_pwsh7_module_paths_first(self):
        paths = sorted(SCRIPTS.glob('*.ps1.tmpl'))
        outcomes = self.module_guards([self.render(path, sorted(WINDOWS_FULL) + ['code-server', 'zsh'])
                                      for path in paths])
        self.assertEqual(len(outcomes), len(paths))
        for path, valid in zip(paths, outcomes):
            with self.subTest(path=path.name): self.assertTrue(valid)


if __name__ == '__main__':
    shell = os.environ.get('POWERSHELL_TEST_EXE') or shutil.which('pwsh') or shutil.which('powershell')
    if not shell or not Path(shell).is_file():
        print('Required PowerShell runtime missing: set POWERSHELL_TEST_EXE', file=sys.stderr)
        sys.exit(2)
    suite = unittest.TestSuite(WindowsModuleGuardRuntimeTest(name) for name in (
        'test_module_guard_ast_param_and_no_param_positive_negative',
        'test_windows_ps1_scripts_drop_pwsh7_module_paths_first'))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(not result.wasSuccessful())
