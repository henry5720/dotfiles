"""跨平台靜態 Windows workflow 契約；真 PowerShell 測例走專用入口。"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / '.github/workflows/windows.yml'


class WindowsCiGateTest(unittest.TestCase):
    def test_both_status_checks_share_exact_allowlist(self):
        text = WORKFLOW.read_text(encoding='utf-8')
        self.assertEqual(text.count('Get-UnexpectedWindowsPending -Lines'), 2)
        self.assertNotIn("$_ -notmatch 'zz-install-failed-summary'", text)
        self.assertIn("'FullyQualifiedErrorId', '這次裝失敗', '沒裝好', '找不到 winget', '找不到 mise'", text)
        self.assertIn("if ($bad)", text)
        self.assertIn('python script/tests/windows_ci_gate_runtime.py', text)
        self.assertIn('Get-Command pwsh -CommandType Application -ErrorAction Stop', text)



if __name__ == '__main__':
    unittest.main()
