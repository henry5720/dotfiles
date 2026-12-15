import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class HomeInit(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / 'my code'
        (self.root / '.git').mkdir(parents=True)
        (self.root / 'home.code-workspace').touch()
        (self.root / 'orca-projects.txt').write_text('alpha\nbeta\n')
        self.tool = self.home / 'home-init'
        source = Path(__file__).resolve().parents[2] / 'home/dot_local/bin/executable_home-init.tmpl'
        self.tool.write_text(source.read_text().replace('{{ includeTemplate "home-repo" . | toJson }}', '"~/my code"'))

    def invoke(self, *args, expected=0):
        p = subprocess.run([sys.executable, self.tool, *args], text=True, capture_output=True,
                           env=dict(os.environ, HOME=str(self.home), ORCA_CLI_COMMAND=str(self.home / 'orca')))
        self.assertEqual(p.returncode, expected, p.stderr)
        return p.stdout

    def test_layout(self):
        (self.root / 'repo-groups.txt').write_text('Example company\n')
        repo = self.root / 'alpha'
        subprocess.run(['git', 'init', '-q', repo], check=True)
        subprocess.run(['git', '-C', repo, 'remote', 'add', 'origin',
                        'git@github.com:Example/alpha.git'], check=True)
        self.invoke('--check', expected=1)
        self.invoke()
        link = self.root / 'company/alpha'
        self.assertTrue(link.samefile(repo))
        self.invoke('--check')
        link.unlink()
        link.mkdir()
        self.invoke(expected=2)
        self.assertFalse(link.is_symlink())

    def test_clone_preview(self):
        (self.root / 'repo-groups.txt').write_text('Example personal\n')
        preview = self.invoke('--dry-run', '--clone', 'Example/alpha')
        self.assertIn('personal/alpha', preview)
        self.assertFalse((self.root / 'personal').exists())
        self.invoke('--dry-run', '--clone', 'Example/..', expected=2)
        self.invoke('--dry-run', '--clone', 'Unknown/alpha', expected=2)
        (self.root / 'alpha').mkdir()
        self.invoke('--dry-run', '--clone', 'Example/alpha', expected=2)

    def test_repeat(self):
        target = self.home / '.config/skillshare'
        target.mkdir(parents=True)
        self.invoke('--dry-run')
        self.invoke('--check', expected=1)
        self.assertFalse((self.root / 'company').exists())
        self.invoke()
        self.assertTrue((self.root / 'configs/agent-config').samefile(target))
        self.invoke('--check')
        self.assertIn('無需變更', self.invoke())

    def test_conflict_blocks_all_writes(self):
        (self.root / 'configs').mkdir()
        link = self.root / 'configs/dotfiles'
        link.symlink_to(self.home / 'missing')
        self.invoke(expected=2)
        self.assertTrue(link.is_symlink())
        self.assertFalse((self.root / 'worktrees').exists())

    def test_custom_base_blocks_writes(self):
        (self.root / 'alpha/.git').mkdir(parents=True)
        cli = self.home / 'orca'
        cli.write_text('''#!/bin/sh
case "$1 $2" in
  'repo list') echo '{"ok":true,"result":{"repos":[{"path":"'"$HOME"'/my code/alpha","kind":"git","id":"a","worktreeBasePath":"/custom"}]}}';;
  'project setups') echo '{"ok":true,"result":{"setups":[{"repoId":"a","hostId":"local","id":"s"}]}}';;
  *) touch "$HOME/unexpected-write"; exit 1;;
esac
''')
        cli.chmod(0o700)
        self.invoke('--orca', expected=2)
        self.assertFalse((self.home / 'unexpected-write').exists())
        self.assertFalse((self.root / 'worktrees').exists())

    def test_orca_preview(self):
        cli = self.home / 'orca'
        cli.write_text('''#!/bin/sh
case "$1 $2" in
  'repo list') echo '{"ok":true,"result":{"repos":[]}}';;
  'project setups') echo '{"ok":true,"result":{"setups":[]}}';;
  *) exit 1;;
esac
''')
        cli.chmod(0o700)
        (self.root / 'alpha/.git').mkdir(parents=True)
        (self.root / 'company/beta/.git').mkdir(parents=True)
        (self.root / 'company/alpha').symlink_to('../alpha')
        (self.root / 'orca-projects.txt').write_text('alpha\nbeta\nalpha\n')
        self.assertEqual(self.invoke('--orca', '--dry-run').count('Orca 加入'), 3)
        (self.root / 'company/alpha').unlink()
        self.assertFalse((self.root / 'worktrees').exists())
        (self.root / 'company/alpha/.git').mkdir(parents=True)
        self.invoke('--orca', expected=2)
        self.assertFalse((self.root / 'worktrees').exists())
