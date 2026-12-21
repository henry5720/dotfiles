"""專用 PowerShell CI gate：不由通用 discover 收取；缺 runtime 必須失敗。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / '.github/workflows/windows.yml'


class WindowsCiRuntimeTest(unittest.TestCase):
    def test_existing_install_failure_guard_still_rejects_errors(self):
        import re
        text = WORKFLOW.read_text(encoding="utf-8")
        patterns = re.search(r"-Pattern ('FullyQualifiedErrorId'.*)", text).group(1)
        self.assertEqual(patterns, "'FullyQualifiedErrorId', '這次裝失敗', '沒裝好', '找不到 winget', '找不到 mise'")
        shell = os.environ.get('POWERSHELL_TEST_EXE') or shutil.which('pwsh') or shutil.which('powershell')
        self.assertTrue(shell)
        script = "$patterns=@("+patterns+"); $answer=@(); foreach($line in @('installed','FullyQualifiedErrorId: fixture','這次裝失敗','沒裝好','找不到 winget','找不到 mise')){$answer+= [bool]($line | Select-String -Pattern $patterns)}; ConvertTo-Json -InputObject $answer -Compress"
        result = subprocess.run([shell,'-NoProfile','-NonInteractive','-Command',script],capture_output=True,encoding='utf-8',timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout),[False,True,True,True,True,True])

    def test_metadata_records_actual_identity_and_rejects_drift(self):
        shell = os.environ.get('POWERSHELL_TEST_EXE') or shutil.which('pwsh') or shutil.which('powershell')
        self.assertTrue(shell)
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)/'skillshare'; source.mkdir()
            def git(*args):
                return subprocess.check_output(['git','-C',str(source),*args],text=True).strip()
            git('init','-q')
            git('config','user.name','fixture'); git('config','user.email','fixture@example.invalid')
            git('remote','add','origin','https://github.com/henry5720/agent-config.git')
            for name in ('skills/remote-access/scripts/remote-access','skills/device-access/scripts/device-access','skills/remote-access/scripts/requirements-mcp.txt','skills/windows-sop/scripts/windows-mcp-hosts','skills/windows-sop/scripts/requirements-mcp.txt'):
                path=source/name; path.parent.mkdir(parents=True,exist_ok=True); path.write_text('fixture')
            git('add','.'); git('commit','-qm','fixture')
            sha=git('rev-parse','HEAD'); tree=git('rev-parse','HEAD^{tree}')
            output=Path(temp)/'metadata.json'
            env={**os.environ,'APPDATA':temp,'EXPECTED_CONSUMER_SHA':sha,'EXPECTED_CONSUMER_TREE':tree,'GITHUB_SHA':'9'*40}
            command=[shell,'-NoProfile','-NonInteractive','-File',str(ROOT/'script/tests/windows-ci-source-metadata.ps1'),'-Output',str(output)]
            result=subprocess.run(command,env=env,capture_output=True,encoding='utf-8',timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)
            data=json.loads(output.read_text()); self.assertEqual((data['consumer'],data['tree']),(sha,tree))
            drift=subprocess.run(command,env={**env,'EXPECTED_CONSUMER_SHA':'0'*40},capture_output=True,encoding='utf-8',timeout=30)
            self.assertNotEqual(drift.returncode,0)
            self.assertIn('drifted',drift.stderr)
            self.assertEqual(json.loads(output.read_text())['consumer'],sha)

    def test_real_powershell_pending_cases(self):
        shell = os.environ.get('POWERSHELL_TEST_EXE') or shutil.which('pwsh') or shutil.which('powershell')
        self.assertTrue(shell, 'Set POWERSHELL_TEST_EXE to verified PowerShell for CI contract tests')
        path = str(ROOT / 'script/tests/windows-ci-status.ps1').replace("'", "''")
        cases = [[], [' R .chezmoiscripts/zy-device-entry.ps1'],
                 [' R .chezmoiscripts/zz-install-failed-summary.ps1'],
                 [' R .chezmoiscripts/zy-device-entry.ps1', ' R .chezmoiscripts/install-mise.ps1'],
                 [' R .chezmoiscripts/unknown.ps1'], [' R .chezmoiscripts/zy-device-entry.ps1.extra'],
                 [' M .chezmoiscripts/zy-device-entry.ps1']]
        script = ". '" + path + "'; $cases = ConvertFrom-Json $env:CI_GATE_CASES; $answer=@(); foreach($case in $cases){$answer+=,@(Get-UnexpectedWindowsPending -Lines @($case)).Count}; ConvertTo-Json -InputObject $answer -Compress"
        result = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-Command', script],
                                env={**os.environ, 'CI_GATE_CASES':json.dumps(cases)}, capture_output=True,
                                encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [0,0,0,1,1,1,1])


if __name__ == '__main__':
    import sys
    shell = os.environ.get('POWERSHELL_TEST_EXE') or shutil.which('pwsh') or shutil.which('powershell')
    if not shell or not Path(shell).is_file():
        print('Required PowerShell runtime missing: set POWERSHELL_TEST_EXE or install PowerShell for this dedicated entry', file=sys.stderr)
        sys.exit(2)
    from test_windows_ci_gate import WindowsCiGateTest
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(WindowsCiGateTest),
                                unittest.defaultTestLoader.loadTestsFromTestCase(WindowsCiRuntimeTest)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(not result.wasSuccessful())
