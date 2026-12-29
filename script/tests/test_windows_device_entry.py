#!/usr/bin/env python3
"""正式原生入口的部署／固定 source 契約；runtime 證據由 Windows fixture 提供。"""
import base64
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_render_snapshot import ENVS, ROOT, Renderer

SCRIPT = ROOT / 'home/.chezmoiscripts/run_after_zy-device-entry.ps1.tmpl'


class WindowsDeviceEntryRenderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.renderer = Renderer(self.tmp.name)

    def render(self, tools):
        return self.renderer.run({**ENVS['windows'], 'tools': tools}, 'execute-template',
                                 stdin=SCRIPT.read_text(encoding='utf-8'))

    def test_agent_config_gate_and_ascii(self):
        self.assertEqual(self.render([]).strip(), '')
        out = self.render(['agent-config'])
        self.assertTrue(out.isascii())
        self.assertIn('Install-DeviceEntry -Uv $uv -RegisteredPath $registered', out)
        self.assertIn('which uv', out)
        self.assertIn('--cd $HOME', out)

    def test_registry_reader_is_explicit_read_only_seam(self):
        out = self.render(['agent-config'])
        self.assertTrue(out.lstrip().startswith('param([scriptblock]$ReadRegisteredPath'))
        self.assertIn('$registered = & $ReadRegisteredPath', out)
        self.assertIn("GetEnvironmentVariable('Path','Machine')", out)
        self.assertIn("GetEnvironmentVariable('Path','User')", out)
        self.assertNotIn('NATIVE_REGISTERED_PATH_FILE', out)

    def test_compiles_exact_repository_source_not_interpolated_paths(self):
        out = self.render(['agent-config'])
        encoded = re.search(r"\$script:DeviceEntryCode = T '([^']+)'", out).group(1)
        fixed = (ROOT / 'home/.chezmoitemplates/windows-device-launcher.cs').read_bytes()
        self.assertEqual(base64.b64decode(encoded), fixed)
        self.assertIn('[IO.File]::WriteAllText($sourceFile, $script:DeviceEntryCode, $utf8bom)', out)
        self.assertIn("$start.FileName = $compiler", out)
        self.assertNotIn('mcp==', out)
        self.assertNotIn('PyYAML==', out)

    def test_no_new_global_path_or_policy_write(self):
        out = self.render(['agent-config'])
        for forbidden in ('SetEnvironmentVariable', 'Set-ItemProperty', 'ExecutionPolicy', 'taskkill', 'Stop-Process'):
            self.assertNotIn(forbidden, out)
        self.assertIn("GetEnvironmentVariable('Path','User')", out)
        self.assertIn('restart the client yourself', out)

    def test_posix_new_alias_and_old_alias_share_source(self):
        for entry in ('remote-access', 'device-access'):
            template = (ROOT / 'home/dot_local/bin' / ('symlink_' + entry + '.tmpl')).read_text()
            target = self.renderer.run(ENVS['debian-root'], 'execute-template', stdin=template).strip()
            self.assertEqual(target, '/home/snapshot/.config/skillshare/skills/' + entry + '/scripts/' + entry)

    def test_windows_never_manages_posix_symlinks(self):
        managed = self.renderer.run({**ENVS['windows'], 'tools':['agent-config']},
                                    'managed', '--path-style=relative').splitlines()
        self.assertIn('.chezmoiscripts/zy-device-entry.ps1', managed)
        self.assertNotIn('.local/bin/remote-access', managed)
        self.assertNotIn('.local/bin/device-access', managed)

    def test_windows_mcp_hosts_launcher_points_at_windows_sop(self):
        template = (ROOT / 'home/dot_local/bin/symlink_windows-mcp-hosts.tmpl').read_text()
        target = self.renderer.run(ENVS['debian-root'], 'execute-template', stdin=template).strip()
        self.assertEqual(target, '/home/snapshot/.config/skillshare/skills/windows-sop/scripts/windows-mcp-hosts')
        managed = self.renderer.run({**ENVS['windows'], 'tools': ['agent-config']},
                                    'managed', '--path-style=relative').splitlines()
        self.assertNotIn('.local/bin/windows-mcp-hosts', managed)

    def test_native_entry_knows_windows_mcp_hosts(self):
        launcher = (ROOT / 'home/.chezmoitemplates/windows-device-launcher.cs').read_text()
        self.assertIn('"windows-mcp-hosts"', launcher)
        self.assertIn('"windows-sop"', launcher)
        out = self.render(['agent-config'])
        self.assertIn("'windows-mcp-hosts.exe','windows-mcp-hosts.json'", out)
        # 舊 agent-config 沒有 windows-sop 時只裝舊兩個入口，不能因此整個失敗
        self.assertIn("skills\\windows-sop\\scripts\\windows-mcp-hosts", out)

    def test_posix_aliases_follow_agent_config_selection(self):
        for tools in ([], ['agent-config']):
            managed = self.renderer.run({**ENVS['debian-root'], 'tools':tools},
                                        'managed', '--path-style=relative').splitlines()
            for entry in ('remote-access', 'device-access', 'windows-mcp-hosts'):
                self.assertEqual('.local/bin/' + entry in managed, bool(tools))
            self.assertNotIn('.chezmoiscripts/zy-device-entry.ps1', managed)

    def test_target_order_is_after_install_sync_before_summary(self):
        names = ['install-mise.ps1', 'install-agent-config.ps1', 'sync-skillshare.ps1',
                 'zy-device-entry.ps1', 'zz-install-failed-summary.ps1']
        ordered = sorted(names)
        self.assertGreater(ordered.index(names[3]), max(ordered.index(n) for n in names[:3]))
        self.assertLess(ordered.index(names[3]), ordered.index(names[4]))


if __name__ == '__main__':
    unittest.main()
