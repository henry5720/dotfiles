"""三個 path-filtered workflow 改成 changes job 後的靜態契約，並實跑 changes 的 bash 片段。"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / '.github/workflows'

# 改之前 on.pull_request.paths 的清單（device-entry 的入口 symlink 後來只剩 windows-mcp-hosts；macos、windows 的 push.paths 與此相同）
OLD_PATHS = {
    'macos': ['home/**', '.github/workflows/macos.yml'],
    'windows': [
        'home/**', '.github/workflows/windows.yml',
        'script/tests/test_terminal_profiles.py', 'script/tests/test_windows.py',
        'script/tests/windows_module_guard_runtime.py', 'script/tests/ps1_module_guard.ps1',
    ],
    'windows-device-entry': [
        '.github/workflows/windows-device-entry.yml', 'home/.chezmoiignore',
        'home/.chezmoitemplates/windows-device-*', 'home/dot_local/bin/*windows-mcp-hosts*',
        'home/.chezmoiscripts/*device*',
        'home/.chezmoiscripts/*skillshare*', 'home/.chezmoiscripts/*agent-config*',
        'home/dot_config/opencode/modify_private_opencode.json.tmpl',
        'home/AppData/Roaming/skillshare/modify_config.yaml',
        'script/tests/test_windows_device_entry.py', 'script/tests/windows_device_entry_fixture.py',
        'script/tests/windows_process_job.py', 'script/tests/opencode_native_lease.py',
        'script/tests/native_launcher_checks.py', 'script/tests/compile-windows-device-entry.ps1',
        'script/tests/windows-device-installer-checks.ps1', 'script/tests/windows-device-compiler-case.ps1',
        'script/tests/native_compiler_matrix.py', 'script/tests/native_resolver_checks.py',
        'script/tests/native-job-limit-prototype.cs', 'script/tests/native-job-limit-prototype.ps1',
        'script/tests/native_job_limit_prototype.py', 'script/tests/native_lifecycle_regression.py',
        'script/tests/instrument_lifecycle_api.py', 'script/tests/instrument_lifecycle_branches.py',
        'script/tests/unicode_compiler_probe.py', 'script/tests/unicode-compiler-case.ps1',
        'script/tests/windows-unicode-compiler-checks.ps1', 'script/tests/test_native_compiler_contract.py',
        'script/tests/compile-lifecycle-regression.ps1', 'script/tests/windows-device-resolver-call.ps1',
        'script/tests/windows-device-entry.ps1',
    ],
}
# 測試 job 與它們固定的 check 名稱（ruleset 靠名字對 check）
TEST_JOBS = {
    'macos': {'init-apply': 'macOS init --apply (${{ matrix.use }})'},
    'windows': {'init-apply': 'Windows init --apply (${{ matrix.use }})'},
    'windows-device-entry': {'native-entry': None},
}
# matrix job 被跳過時回報的名字不展開 matrix，required check 改看這些沒有 matrix 的彙總 job
RESULT_JOBS = {'macos': 'macOS result', 'windows': 'Windows result'}
# 路徑 -> 哪些 workflow 該跑（原 paths 語意）
CASES = {
    'home/x': {'macos', 'windows'},
    'docs/a.md': set(),
    'README.md': set(),
    'script/tests/test_windows.py': {'windows'},
    '.github/workflows/windows.yml': {'windows'},
    '.github/workflows/macos.yml': {'macos'},
    'home/.chezmoiignore': {'macos', 'windows', 'windows-device-entry'},
}


def load(name):
    return yaml.safe_load((WF / f'{name}.yml').read_text(encoding='utf-8'))


def diff_script(wf):
    step = next(s for s in wf['jobs']['changes']['steps'] if s.get('id') == 'diff')
    return step['run']


def patterns(name):
    out = []
    grab = False
    for line in diff_script(load(name)).splitlines():
        s = line.strip()
        if s == 'patterns=(':
            grab = True
        elif grab and s == ')':
            break
        elif grab:
            out.append(s.strip("'"))
    return out


class ChangesJobTest(unittest.TestCase):
    def test_structure(self):
        for name, jobs in TEST_JOBS.items():
            with self.subTest(name):
                wf = load(name)
                on = wf[True]  # PyYAML 把 `on` 當成 True
                for ev in ('pull_request', 'push'):
                    self.assertNotIn('paths', on.get(ev) or {})
                self.assertIn('workflow_dispatch', on)
                self.assertIn('changes', wf['jobs'])
                self.assertEqual(set(wf['jobs']) - {'changes', 'result'}, set(jobs))
                for job, check_name in jobs.items():
                    j = wf['jobs'][job]
                    self.assertEqual(j['needs'], 'changes')
                    self.assertEqual(j['if'], "needs.changes.outputs.run == 'true'")
                    self.assertEqual(j.get('name'), check_name)

    def test_result_job_gates_matrix_jobs(self):
        for name, check_name in RESULT_JOBS.items():
            with self.subTest(name):
                j = load(name)['jobs']['result']
                self.assertEqual(j['name'], check_name)
                self.assertNotIn('strategy', j)
                self.assertEqual(j['if'], 'always()')
                self.assertEqual(set(j['needs']), {'changes', *TEST_JOBS[name]})
                script = j['steps'][-1]['run']
                for changes, init, ok in [('success', 'success', True), ('success', 'skipped', True),
                                          ('success', 'failure', False), ('success', 'cancelled', False),
                                          ('failure', 'skipped', False)]:
                    r = subprocess.run(['bash', '-ec', script], env={'CHANGES': changes, 'INIT_APPLY': init, 'PATH': '/usr/bin:/bin'},
                                       capture_output=True)
                    self.assertEqual(r.returncode == 0, ok, (changes, init))

    def test_patterns_equal_old_paths(self):
        for name, old in OLD_PATHS.items():
            with self.subTest(name):
                self.assertEqual(patterns(name), old)

    def run_snippet(self, name, changed):
        with tempfile.TemporaryDirectory() as d:
            def git(*a):
                return subprocess.check_output(['git', '-C', d, *a], text=True).strip()
            git('init', '-q')
            git('config', 'user.email', 't@t')
            git('config', 'user.name', 't')
            (Path(d) / 'seed').write_text('x')
            git('add', '-A')
            git('commit', '-qm', 'a')
            base = git('rev-parse', 'HEAD')
            f = Path(d) / changed
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text('y')
            git('add', '-A')
            git('commit', '-qm', 'b')
            out = Path(d) / 'out'
            env = dict(os.environ, EVENT='pull_request', BASE=base, HEAD=git('rev-parse', 'HEAD'),
                       GITHUB_OUTPUT=str(out))
            subprocess.run(['bash', '-c', diff_script(load(name))], cwd=d, env=env, check=True)
            return out.read_text().strip()

    def test_snippet_matches_old_paths_semantics(self):
        for path, expected in CASES.items():
            for name in OLD_PATHS:
                with self.subTest(path=path, workflow=name):
                    want = 'run=true' if name in expected else 'run=false'
                    self.assertEqual(self.run_snippet(name, path), want)

    def test_dispatch_always_runs(self):
        for name in OLD_PATHS:
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                out = Path(d) / 'out'
                env = dict(os.environ, EVENT='workflow_dispatch', BASE='', HEAD='', GITHUB_OUTPUT=str(out))
                subprocess.run(['bash', '-c', diff_script(load(name))], cwd=d, env=env, check=True)
                self.assertEqual(out.read_text().strip(), 'run=true')


if __name__ == '__main__':
    unittest.main()
