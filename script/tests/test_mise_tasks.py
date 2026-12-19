#!/usr/bin/env python3
"""mise 全域 Tasks(#490):用這台的真 mise 跑 repo 裡那份 tasks.toml,家目錄是暫時的,不碰真的 ~/.config/mise。

明確指定全域任務的寫法是 `mise -C $HOME run <任務>`:`mise run --global <任務>` 不接受任務名
(mise 2026.11 實測:「the argument '--global' cannot be used with '[TASK]'」),而在專案目錄裡
同名的專案任務會蓋掉全域那個。全域任務本來就在家目錄跑,-C 只改「看得到哪些任務」。
"""
import base64
import json
import os
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TASKS = ROOT / "home/dot_config/mise/conf.d/tasks.toml"
MISE = shutil.which("mise")


@unittest.skipUnless(MISE, "這台沒有 mise")
class MiseHome(unittest.TestCase):
    """暫時家目錄 + 只有 mise 與 /usr/bin:/bin 的 PATH;子類別放測試。"""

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



class MiseTasksTest(MiseHome):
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


class CuaRemoteTest(MiseHome):
    """cua:remote(#493):Linux 經 SSH 叫 Windows 那台 herdr pane 跑官方 cua-driver。ssh 是假的,只記錄被叫了什麼。"""

    # herdr 0.9.5 實際回的樣子:cwd 的反斜線沒跳脫,不是合法 JSON
    CREATE = r'{"id":"cli:workspace:create","result":{"root_pane":{"cwd":"D:\code\","pane_id":"w5:p1","workspace_id":"w5"},"type":"workspace_created","workspace":{"label":"cua-ps","workspace_id":"w5"}}}'

    def setUp(self):
        super().setUp()
        # PATH 只放 mise 與任務會用的基本指令,不能有真的 ssh:測試絕不連到任何一台
        for tool in ("sh", "sed", "iconv", "base64", "tr", "cat", "tail"):
            os.symlink(shutil.which(tool), self.bin / tool)
        self.env["PATH"] = str(self.bin)
        self.log = self.dir / "ssh.log"
        self.pane_text = self.dir / "pane.txt"

    def fake_ssh(self, pane_text, herdr_missing=False):
        """假的 ssh:記下每次的參數;照 herdr 子指令回固定內容。herdr_missing:那台叫不到 herdr。"""
        self.pane_text.write_text(pane_text)
        (self.dir / "create.json").write_text(self.CREATE)
        ssh = self.bin / "ssh"
        ssh.write_text(f"""#!/bin/sh
echo "$*" >> {self.log}
{"echo herdr: not recognized >&2; exit 1" if herdr_missing else ""}
case "$*" in
  *"workspace create"*) cat {self.dir}/create.json ;;
  *"pane read"*) cat {self.pane_text} ;;
esac
""")
        ssh.chmod(0o755)

    def ssh_calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def remote(self, *args):
        return self.mise("-C", str(self.home), "run", "cua:remote", *args)

    def test_missing_ssh_fails_with_its_name(self):
        r = self.remote("desktop", "ps")
        self.assertEqual(r.returncode, 127, r.stderr)
        self.assertIn("缺 ssh", r.stderr)


    def test_passes_pane_output_and_exit_code_back_and_closes_its_workspace(self):
        # pane 裡的提示列、encoded 指令那行都不該印出來,只印兩個標記之間的
        self.fake_ssh("\r\n❯ powershell -EncodedCommand AAAA\r\nCUA-TASK-BEGIN\r\n"
                      "Cua Driver daemon is not running\r\nCUA-TASK-EXIT=1\r\n\r\n❯\r\n")
        r = self.remote("desktop", "ps")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("Cua Driver daemon is not running", r.stdout)
        self.assertNotIn("CUA-TASK", r.stdout)
        self.assertNotIn("EncodedCommand", r.stdout)
        calls = self.ssh_calls()
        self.assertTrue(all(c.startswith("-n desktop ") for c in calls), calls)
        self.assertIn("herdr workspace create", calls[0])
        self.assertEqual(calls[-1], "-n desktop herdr workspace close w5")


    def sent_powershell(self):
        run = next(c for c in self.ssh_calls() if "herdr pane run" in c)
        b64 = run.split("-EncodedCommand ", 1)[1].rstrip('"')
        return base64.b64decode(b64).decode("utf-16-le")

    def test_down_stops_only_the_given_pid(self):
        self.fake_ssh("CUA-TASK-BEGIN\nCua Driver daemon stopped\nCUA-TASK-EXIT=0\n")
        r = self.remote("desktop", "down", "27380")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("stop --expected-pid 27380;", self.sent_powershell())

    def test_down_without_a_numeric_pid_refuses_before_connecting(self):
        self.fake_ssh("")
        for args in (("desktop", "down"), ("desktop", "down", "1;calc")):
            r = self.remote(*args)
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn("PID", r.stderr)
        self.assertEqual(self.ssh_calls(), [])

    def test_host_must_be_given(self):
        self.fake_ssh("")
        r = self.remote()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("<host>", r.stderr)
        self.assertEqual(self.ssh_calls(), [])


    def test_missing_herdr_on_the_host_fails_with_a_hint(self):
        self.fake_ssh("", herdr_missing=True)
        r = self.remote("laptop", "ps")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("沒裝 herdr", r.stderr)
        self.assertEqual(len(self.ssh_calls()), 1)

    def test_remote_up_sends_the_same_powershell_as_local_cua_up(self):
        # 本機 cua:up(cmd 跑 powershell -Command "...; exit $c")和遠端 up 要是同一段,改一邊忘了另一邊會在這裡抓到
        with open(TASKS, "rb") as f:
            win = tomllib.load(f)["tasks"]["cua:up"]["run_windows"]
        local = win.split('-Command "', 1)[1].removesuffix('; exit $c"')
        self.fake_ssh("CUA-TASK-BEGIN\nstarted pid: 4242\nCUA-TASK-EXIT=0\n")
        r = self.remote("desktop", "up")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("started pid: 4242", r.stdout)
        self.assertIn(local, self.sent_powershell())
        self.assertIn("Start-Process $cua serve -WindowStyle Hidden -PassThru", local)

    def test_local_up_on_linux_points_to_cua_remote(self):
        r = self.mise("-C", str(self.home), "run", "cua:up")
        self.assertEqual(r.returncode, 2)
        self.assertIn("cua:remote", r.stderr)


if __name__ == "__main__":
    unittest.main()
