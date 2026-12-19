#!/usr/bin/env python3
"""mise 全域 Tasks(#490):用這台的真 mise 跑 repo 裡那份 tasks.toml,家目錄是暫時的,不碰真的 ~/.config/mise。

明確指定全域任務的寫法是 `mise -C $HOME run <任務>`:`mise run --global <任務>` 不接受任務名
(mise 2026.11 實測:「the argument '--global' cannot be used with '[TASK]'」),而在專案目錄裡
同名的專案任務會蓋掉全域那個。全域任務本來就在家目錄跑,-C 只改「看得到哪些任務」。
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TASKS = ROOT / "home/dot_config/mise/conf.d/tasks.toml"
MISE = shutil.which("mise")


@unittest.skipUnless(MISE, "這台沒有 mise")
class MiseTasksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.home = self.dir / "home"
        conf_d = self.home / ".config/mise/conf.d"
        conf_d.mkdir(parents=True)
        shutil.copy(TASKS, conf_d / "tasks.toml")
        # 專案定義同名任務,看全域那個會不會被蓋掉
        self.proj = self.dir / "proj"
        self.proj.mkdir()
        (self.proj / "mise.toml").write_text('[tasks."chezmoi:status"]\nrun = "echo PROJECT"\n')
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        os.symlink(MISE, self.bin / "mise")
        self.env = {
            "HOME": str(self.home),
            # 只有 mise 與基本指令,沒有 chezmoi
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "MISE_TRUSTED_CONFIG_PATHS": str(self.proj),
            "MISE_YES": "1",
            "NO_COLOR": "1",
        }

    def tearDown(self):
        self.tmp.cleanup()

    def mise(self, *args):
        return subprocess.run([MISE, *args], cwd=self.proj, env=self.env, capture_output=True, text=True,
                              timeout=60)

    def fake_chezmoi(self):
        chezmoi = self.bin / "chezmoi"
        chezmoi.write_text('#!/bin/sh\necho "fake chezmoi $*"\n')
        chezmoi.chmod(0o755)

    # ===============================================================
    # 給 Agent 發現:結構化清單
    # ===============================================================
    def test_global_tasks_listed_as_json_from_inside_a_project(self):
        r = self.mise("-C", str(self.home), "tasks", "ls", "--global", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        tasks = {t["name"]: t for t in json.loads(r.stdout)}
        self.assertIn("chezmoi:status", tasks)
        self.assertTrue(tasks["chezmoi:status"]["global"])
        self.assertTrue(tasks["chezmoi:status"]["description"])

    # ===============================================================
    # 專案同名任務不會蓋掉明確指定的全域任務
    # ===============================================================
    def test_explicit_global_run_ignores_same_named_project_task(self):
        self.fake_chezmoi()
        self.assertIn("PROJECT", self.mise("run", "chezmoi:status").stdout)
        r = self.mise("-C", str(self.home), "run", "chezmoi:status")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("fake chezmoi status", r.stdout)
        self.assertNotIn("PROJECT", r.stdout)

    # ===============================================================
    # 呼叫非 mise 安裝的工具;缺工具時說缺什麼,不安裝
    # ===============================================================
    def test_missing_tool_fails_with_its_name_and_installs_nothing(self):
        r = self.mise("-C", str(self.home), "run", "chezmoi:status")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("缺 chezmoi", r.stderr)
        self.assertFalse((self.home / ".local/share/mise/installs").exists())


if __name__ == "__main__":
    unittest.main()
