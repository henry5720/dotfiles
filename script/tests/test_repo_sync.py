#!/usr/bin/env python3
"""repo-sync:能快轉的更新;分岔、會蓋到未提交檔的保留原狀並以 1 結束;agent-company 不動。"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "home/dot_local/bin/executable_repo-sync.tmpl"
ROOT_TMPL = '{{ regexReplaceAllLiteral "^~/" (includeTemplate "home-repo" .) "$HOME/" }}'


class RepoSyncTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.env = dict(os.environ, HOME=str(self.home), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        source = SOURCE.read_text()
        self.assertIn(ROOT_TMPL, source)
        self.tool = self.home / "repo-sync"
        self.tool.write_text(source.replace(ROOT_TMPL, "$HOME/my code/"))
        self.upstream = self.home / "upstream"
        self.git(self.home, "init", "-q", "-b", "main", str(self.upstream))
        self.commit(self.upstream, "old")

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, text=True, capture_output=True).stdout.strip()

    def commit(self, repo, text):
        (repo / "f").write_text(text)
        self.git(repo, "add", "f")
        self.git(repo, "commit", "-qm", text)

    def clone(self, path):
        dest = self.home / "my code" / path
        self.git(self.home, "clone", "-q", str(self.upstream), str(dest))
        return dest

    def run_tool(self):
        return subprocess.run(["bash", str(self.tool)], env=self.env, text=True, capture_output=True)

    def test_fast_forward_and_skip(self):
        behind, skipped = self.clone("company/behind"), self.clone("personal/agent-company")
        self.commit(self.upstream, "new")
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("更新 behind", result.stdout)
        self.assertEqual((behind / "f").read_text(), "new")
        self.assertEqual((skipped / "f").read_text(), "old")

    def test_refuses_without_losing_work(self):
        dirty, diverged = self.clone("company/dirty"), self.clone("company/diverged")
        last = self.clone("personal/last")
        (dirty / "f").write_text("wip")
        self.commit(diverged, "local")
        self.commit(self.upstream, "new")
        result = self.run_tool()
        self.assertEqual(result.returncode, 1)
        self.assertIn("失敗 dirty", result.stdout)
        self.assertIn("失敗 diverged", result.stdout)
        self.assertEqual((dirty / "f").read_text(), "wip")
        self.assertEqual((diverged / "f").read_text(), "local")
        self.assertEqual((last / "f").read_text(), "new")


if __name__ == "__main__":
    unittest.main()
