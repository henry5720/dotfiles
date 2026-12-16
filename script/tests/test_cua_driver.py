#!/usr/bin/env python3
"""Cua Driver：渲染選裝、隔離的 PowerShell I/O fixture；絕不連桌面或跑官方 installer。"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'home/.chezmoiscripts/run_onchange_after_install-cua-driver.ps1.tmpl'
POWERSHELL = os.environ.get('CUA_TEST_POWERSHELL') or shutil.which('powershell') or shutil.which('pwsh')


class CuaDriverTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def render(self, os_name='windows', tools=None, arch='amd64', template=None):
        data = {'chezmoi': {'os': os_name, 'arch': arch, 'homeDir': str(self.root / 'home'),
                           'kernel': {'osrelease': ''}}, 'tools': ['cua-driver'] if tools is None else tools}
        return subprocess.run([
            'chezmoi', '--no-tty', '--source', str(ROOT), '--config', str(self.root / 'none.toml'),
            '--persistent-state', str(self.root / 'state.boltdb'), '--override-data', json.dumps(data),
            'execute-template', template if template is not None else SCRIPT.read_text(encoding='utf-8')],
            stdin=subprocess.DEVNULL, text=True, encoding='utf-8', capture_output=True, check=True).stdout

    def test_only_selected_windows_renders(self):
        self.assertEqual(self.render(tools=[]).strip(), '')
        for os_name in ('linux', 'darwin', 'android'):
            with self.subTest(os=os_name):
                self.assertEqual(self.render(os_name=os_name).strip(), '')
        self.assertTrue(self.render().isascii())

    def test_two_pinned_architectures_and_no_installer(self):
        for arch, asset_arch, sha in (
            ('amd64', 'x86_64', 'd8a984cfad3207abab60fdf80e14b9aeefb81f7676d6f71941611efa264abf7c'),
            ('arm64', 'arm64', '7f69ba4c47dfbd23951e7fb568b865aad355e9235172a1557a8b703a0319dfe0')):
            with self.subTest(arch=arch):
                text = self.render(arch=arch)
                self.assertTrue(text.isascii())
                self.assertIn(f'cua-driver-rs-0.73.7-windows-{asset_arch}.zip', text)
                self.assertIn(sha, text)
                self.assertNotIn('cua.ai/driver/install', text)
                for forbidden in ('Start-Process', 'Stop-Process', 'schtasks', 'Register-ScheduledTask',
                                  'SetEnvironmentVariable', '$env:PATH =', 'herdr restart'):
                    self.assertNotIn(forbidden, text)
                self.assertLess(text.index('if (Test-JunctionBlocked $official)'),
                                text.index('if (Test-Path -LiteralPath $official'))
        self.assertNotIn('Install-CuaDriverRelease -root', self.render(arch='386'))

    def test_artifact_gate_pins_match_installation_table(self):
        gate = (ROOT / '.github/workflows/cua-driver.yml').read_text(encoding='utf-8')
        table = json.loads(self.render(template='{{ .toolTable.tools | toJson }}'))['cua-driver']['release']
        self.assertIn("$version = '" + table['version'] + "'", gate)
        for asset in table['assets'].values():
            self.assertIn(asset['sha256'], gate)

    @unittest.skipUnless(POWERSHELL, 'PowerShell 不在 PATH；Windows CI 必跑 5.1')
    def test_parser_and_fixture_cases(self):
        rendered = self.root / 'rendered.ps1'
        rendered.write_text(self.render(), encoding='ascii')
        for case in ('fresh', 'repeat', 'path-spelling', 'missing', 'official', 'official-broken', 'directory-only', 'junction-blocked',
                     'installed', 'installed-corrupt', 'download-fails', 'bad-hash', 'extract-fails',
                     'missing-exe', 'nested-package', 'directory-as-file', 'bad-signature',
                     'wrong-signer', 'version-fails', 'wrong-version'):
            with self.subTest(case=case):
                run = subprocess.run([
                    POWERSHELL, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                    '-File', str(ROOT / 'script/tests/cua-driver-cases.ps1'),
                    '-Rendered', str(rendered), '-Case', case, '-Root', str(self.root / case)],
                    text=True, encoding='utf-8', capture_output=True, timeout=30)
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                self.assertIn('PASS ' + case, run.stdout)
                if case not in ('fresh', 'repeat', 'path-spelling', 'missing', 'official', 'directory-only', 'installed'):
                    self.assertIn('略過 cua-driver', run.stdout)  # 驗 5.1 到 Python 的 UTF-8 邊界
                print(next(line for line in run.stdout.splitlines() if line.startswith('PASS ')), flush=True)

    def test_version_checker_executes_real_command_and_rejects_failure(self):
        # Linux 上用假 shell executable 跑真正 Get-CuaDriverVersion，不用 Driver 來驗簽。
        if not POWERSHELL or os.name == 'nt':
            self.skipTest('Linux PowerShell 的版本指令測試')
        text = self.render()
        function = re.search(r'function Get-CuaDriverVersion.*?\n}\n', text, re.S).group()
        for code, output, expected in ((0, 'cua-driver 0.73.7', 0), (17, 'failed', 1), (0, '', 1)):
            with self.subTest(code=code, output=output):
                exe = self.root / 'fake-driver'
                exe.write_text(f'#!/bin/sh\nprintf "%s" "{output}"\nexit {code}\n')
                exe.chmod(0o755)
                script = self.root / 'version.ps1'
                script.write_text(function + f"\ntry {{ Get-CuaDriverVersion '{exe}' }} catch {{ exit 1 }}\n")
                run = subprocess.run([POWERSHELL, '-NoProfile', '-File', str(script)], capture_output=True)
                self.assertEqual(run.returncode, expected, run.stderr.decode())


if __name__ == '__main__':
    unittest.main()
