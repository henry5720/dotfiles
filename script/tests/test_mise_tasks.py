#!/usr/bin/env python3
"""mise 全域 Tasks(#490):用這台的真 mise 跑 repo 裡那份 tasks.toml,家目錄是暫時的,不碰真的 ~/.config/mise。

全域任務一律用 `mise -C $HOME run <任務>` 叫,原因見 docs/tools/mise.md〈坑〉。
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
# 有 pwsh 才跑 cua:up 的 PowerShell(假的 cua-driver);Linux 可用 POWERSHELL_TEST_EXE 指 portable pwsh
PWSH = os.environ.get("POWERSHELL_TEST_EXE") or shutil.which("pwsh")


def load_tasks():
    with open(TASKS, "rb") as f:
        return tomllib.load(f)["tasks"]


def cua_up_powershell():
    """本機 cua:up 交給 powershell -Command 的那段(去掉 cmd 那層和結尾的 exit $c)。"""
    win = load_tasks()["cua:up"]["run_windows"]
    return win.split('-Command "', 1)[1].removesuffix('; exit $c"')


# ===============================================================
# tasks.toml 本身:不用 mise 就能檢查的
# ===============================================================
class TasksFileTest(unittest.TestCase):
    def test_run_windows_is_ascii_only(self):
        # cmd 輸出接到 pipe 時用 OEM code page,非 ASCII 會變亂碼(見 tasks.toml 開頭)
        for name, task in load_tasks().items():
            if "run_windows" in task:
                with self.subTest(task=name):
                    self.assertTrue(str(task["run_windows"]).isascii())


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
        for tool in ("sh", "sed", "iconv", "base64", "tr", "cat", "tail", "date", "cp"):
            os.symlink(shutil.which(tool), self.bin / tool)
        self.env["PATH"] = str(self.bin)
        self.log = self.dir / "ssh.log"
        self.pane_text = self.dir / "pane.txt"

    def fake_ssh(self, pane_text, create=None, unreachable=False, herdr_missing=False, server_down=False,
                 timeout=False):
        """假的 ssh:記下每次的參數;照 herdr 子指令回固定內容。

        unreachable:連不上(ssh 自己 exit 255);herdr_missing:那台叫不到 herdr;
        server_down:herdr 在、server 沒在跑;timeout:wait-output 等不到結尾標記。
        """
        self.pane_text.write_text(pane_text)
        (self.dir / "create.json").write_text(self.CREATE if create is None else create)
        ssh = self.bin / "ssh"
        ssh.write_text(f"""#!/bin/sh
printf '%s\\n' "$*" >> {self.log}
{"echo 'ssh: Could not resolve hostname' >&2; exit 255" if unreachable else ""}
{"echo herdr: not recognized >&2; exit 1" if herdr_missing else ""}
case "$*" in
  *"herdr --version"*) echo herdr 0.9.5 ;;
  *"workspace create"*) {"echo 'herdr server is not running' >&2; exit 1" if server_down else f"cat {self.dir}/create.json"} ;;
  *"wait-output"*) {"exit 1" if timeout else ":"} ;;
  *"pane read"*) cat {self.pane_text} ;;
  *" type "*) cat {self.dir}/remote_out.txt ;;
esac
""")
        ssh.chmod(0o755)
        # 假的 scp:把預備好的「截圖」複製到目的地
        (self.dir / "remote_shot.png").write_bytes(b"\x89PNG fake")
        scp = self.bin / "scp"
        scp.write_text(f"""#!/bin/sh
printf '%s\\n' "scp $*" >> {self.log}
cp {self.dir}/remote_shot.png "$3"
""")
        scp.chmod(0o755)

    def ssh_calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def remote(self, *args):
        return self.mise("-C", str(self.home), "run", "cua:remote", *args)

    def sent_powershell(self):
        run = next(c for c in self.ssh_calls() if "herdr pane run" in c)
        b64 = run.split("-EncodedCommand ", 1)[1].rstrip('"')
        return base64.b64decode(b64).decode("utf-16-le")

    # ===============================================================
    # 參數:缺 host、PID 不對,連線前就擋下
    # ===============================================================
    def test_host_must_be_given(self):
        self.fake_ssh("")
        r = self.remote()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("<host>", r.stderr)
        self.assertEqual(self.ssh_calls(), [])

    def test_down_without_a_numeric_pid_refuses_before_connecting(self):
        self.fake_ssh("")
        for args in (("desktop", "down"), ("desktop", "down", "1;calc")):
            r = self.remote(*args)
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn("PID", r.stderr)
        self.assertEqual(self.ssh_calls(), [])

    # ===============================================================
    # 預覽(--dry-run)不連線、不啟動任何東西
    # ===============================================================
    def test_dry_run_connects_to_nothing(self):
        self.fake_ssh("CUA-TASK-BEGIN\nstarted pid: 4242\nCUA-TASK-EXIT=0\n")
        for action in ("up", "ps"):
            r = self.mise("-C", str(self.home), "run", "--dry-run", "cua:remote", "desktop", action)
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.ssh_calls(), [])

    # ===============================================================
    # 正常路徑:印 pane 輸出、傳回 exit code、關自己的 workspace
    # ===============================================================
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

    def test_down_stops_only_the_given_pid(self):
        self.fake_ssh("CUA-TASK-BEGIN\nCua Driver daemon stopped\nCUA-TASK-EXIT=0\n")
        r = self.remote("desktop", "down", "27380")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("stop --expected-pid 27380;", self.sent_powershell())

    def test_remote_up_sends_the_same_powershell_as_local_cua_up(self):
        # 本機 cua:up(cmd 跑 powershell -Command "...; exit $c")和遠端 up 要是同一段,改一邊忘了另一邊會在這裡抓到
        self.fake_ssh("CUA-TASK-BEGIN\nstarted pid: 4242\nCUA-TASK-EXIT=0\n")
        r = self.remote("desktop", "up")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("started pid: 4242", r.stdout)
        local = cua_up_powershell()
        self.assertIn(local, self.sent_powershell())
        self.assertIn("Start-Process $cua serve -WindowStyle Hidden -PassThru", local)

    def test_remote_ps_finds_cua_driver_like_local_cua_up(self):
        # 找 cua-driver 的那段(官方路徑、PATH、缺了報 127)三個動作共用,跟本機 cua:up 一字不差
        self.fake_ssh("CUA-TASK-BEGIN\nCUA-TASK-EXIT=0\n")
        self.remote("desktop", "ps")
        find = cua_up_powershell().split("if ($cua) {", 1)[0]
        self.assertIn("Get-Command cua-driver", find)
        self.assertIn(find, self.sent_powershell())

    # ===============================================================
    # 失敗時說清楚哪一段壞、結果確不確定
    # ===============================================================
    def test_missing_ssh_fails_with_its_name(self):
        r = self.remote("desktop", "ps")
        self.assertEqual(r.returncode, 127, r.stderr)
        self.assertIn("缺 ssh", r.stderr)

    def test_unreachable_host_missing_herdr_and_stopped_server_are_told_apart(self):
        cases = ({"unreachable": True}, "SSH 連不上", 1), \
                ({"herdr_missing": True}, "沒有 herdr", 127), \
                ({"server_down": True}, "herdr server 沒在跑", 1)
        for kwargs, hint, code in cases:
            with self.subTest(hint=hint):
                self.fake_ssh("", **kwargs)
                r = self.remote("laptop", "ps")
                self.assertEqual(r.returncode, code, r.stderr)
                self.assertIn(hint, r.stderr)
                for _, other, _ in cases:
                    if other != hint:
                        self.assertNotIn(other, r.stderr)

    def test_workspace_is_closed_even_when_the_pane_id_cannot_be_read(self):
        self.fake_ssh("", create='{"result":{"workspace":{"label":"cua-ps","workspace_id":"w7"}}}')
        r = self.remote("desktop", "ps")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.ssh_calls()[-1], "-n desktop herdr workspace close w7")

    def test_timeout_says_the_result_is_unknown_and_how_to_check(self):
        self.fake_ssh("CUA-TASK-BEGIN\n", timeout=True)
        r = self.remote("desktop", "down", "27380")
        self.assertEqual(r.returncode, 1)
        self.assertIn("結果不確定", r.stderr)
        self.assertIn("cua:remote desktop ps", r.stderr)
        self.assertEqual(self.ssh_calls()[-1], "-n desktop herdr workspace close w5")

    def test_missing_begin_marker_is_reported_as_truncated(self):
        self.fake_ssh("...\nlast line\nCUA-TASK-EXIT=0\n")
        r = self.remote("desktop", "ps")
        self.assertEqual(r.returncode, 0)
        self.assertIn("截斷", r.stderr)

    # ===============================================================
    # call:輸出寫檔再讀回、截圖 scp 回來、JSON 從 stdin 傳
    # ===============================================================
    CALL_PANE = ("CUA-TASK-BEGIN\nCUA-TASK-OUT=C:\\Users\\me\\AppData\\Local\\Temp\\cua-call-1.txt\n"
                 "CUA-TASK-SHOT=C:\\Users\\me\\AppData\\Local\\Temp\\cua-call-1.png\nCUA-TASK-EXIT=0\n")

    def fake_call(self, pane=None, out=b"\xef\xbb\xbf[{\"title\":\"\xe8\xa8\x98\xe4\xba\x8b\xe6\x9c\xac\"}]\r\n"):
        self.fake_ssh(self.CALL_PANE if pane is None else pane)
        (self.dir / "remote_out.txt").write_bytes(out)

    def test_call_arguments_are_checked_before_connecting(self):
        self.fake_call()
        for args in (("desktop", "call"), ("desktop", "call", "list_windows;calc"), ("desktop", "call", "a b"),
                     ("desktop", "ps", "--screenshot", "x.png")):
            with self.subTest(args=args):
                r = self.remote(*args)
                self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(self.ssh_calls(), [])

    def test_call_reads_the_output_file_back_without_bom_and_deletes_it(self):
        self.fake_call("".join(l for l in self.CALL_PANE.splitlines(True) if "SHOT" not in l))
        r = self.remote("desktop", "call", "list_windows")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), '[{"title":"記事本"}]')
        calls = self.ssh_calls()
        self.assertIn(r'-n desktop type "C:\Users\me\AppData\Local\Temp\cua-call-1.txt"', calls)
        self.assertIn(r'-n desktop del "C:\Users\me\AppData\Local\Temp\cua-call-1.txt"', calls)
        self.assertEqual(calls[-1], "-n desktop herdr workspace close w5")
        self.assertIn("'{}' | & $cua call list_windows ", self.sent_powershell())

    def test_call_output_longer_than_a_pane_read_comes_back_whole(self):
        self.fake_call(out=b"".join(b"line %d\r\n" % i for i in range(5000)))
        r = self.remote("desktop", "call", "get_window_state", '{"pid":1}')
        self.assertEqual(r.stdout.splitlines()[-1], "line 4999")
        self.assertEqual(len(r.stdout.splitlines()), 5000)

    def test_call_json_goes_through_stdin_with_every_single_quote_doubled(self):
        self.fake_call()
        self.remote("desktop", "call", "type_text", "{\"text\":\"it's ‘a’ ‚b‛\"}")
        sent = self.sent_powershell()
        self.assertIn("'{\"text\":\"it''s ‘‘a’’ ‚‚b‛‛\"}' | & $cua call type_text", sent)

    def test_call_passes_the_tool_exit_code_through(self):
        self.fake_call("CUA-TASK-BEGIN\nCUA-TASK-OUT=C:\\t\\o.txt\nCUA-TASK-EXIT=3\n", out=b"error: no such tool\r\n")
        r = self.remote("desktop", "call", "nope")
        self.assertEqual(r.returncode, 3)
        self.assertIn("error: no such tool", r.stdout)

    def test_call_screenshot_is_copied_back_and_deleted_on_the_host(self):
        self.fake_call()
        shot = self.dir / "shot.png"
        r = self.remote("desktop", "call", "get_desktop_state", "--screenshot", str(shot))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(shot.read_bytes(), b"\x89PNG fake")
        self.assertIn("--screenshot-out-file $s", self.sent_powershell())
        calls = self.ssh_calls()
        self.assertIn(f"scp -q desktop:C:/Users/me/AppData/Local/Temp/cua-call-1.png {shot}", calls)
        self.assertIn(r'-n desktop del "C:\Users\me\AppData\Local\Temp\cua-call-1.png"', calls)

    def test_call_waits_longer_than_the_other_actions(self):
        self.fake_call()
        self.remote("desktop", "call", "click")
        self.remote("desktop", "ps")
        waits = [c for c in self.ssh_calls() if "wait-output" in c]
        self.assertIn("--timeout 120000", waits[0])
        self.assertIn("--timeout 60000", waits[1])

    # ===============================================================
    # 在錯的平台跑
    # ===============================================================
    def test_local_up_on_linux_points_to_cua_remote(self):
        r = self.mise("-C", str(self.home), "run", "cua:up")
        self.assertEqual(r.returncode, 2)
        self.assertIn("cua:remote", r.stderr)


@unittest.skipUnless(PWSH, "這台沒有 pwsh(可設 POWERSHELL_TEST_EXE);cua:up 的 PowerShell 只在 Windows 實機驗")
class CuaUpPowerShellTest(unittest.TestCase):
    """cua:up 的 PowerShell 用真 pwsh 跑,cua-driver 是假的。

    只測不必起程序的兩條路:已經在跑、缺 cua-driver。起 Driver 那條要 Start-Process -WindowStyle,
    只有 Windows 有,靠實機。
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        self.log = self.dir / "cua.log"

    def tearDown(self):
        self.tmp.cleanup()

    def fake_cua_driver(self, status_code):
        cua = self.bin / "cua-driver"
        cua.write_text(f'#!/bin/sh\necho "$*" >> {self.log}\necho "fake status"\nexit {status_code}\n')
        cua.chmod(0o755)

    def up(self):
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.dir), "LOCALAPPDATA": str(self.dir / "appdata")}
        return subprocess.run([PWSH, "-NoProfile", "-Command", cua_up_powershell() + "; exit $c"],
                              env=env, capture_output=True, text=True, timeout=60)

    def test_already_running_is_left_alone(self):
        self.fake_cua_driver(0)
        r = self.up()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("already running, not started by this task", r.stdout)
        self.assertNotIn("serve", self.log.read_text())

    def test_missing_cua_driver_exits_127_and_says_where_it_looked(self):
        r = self.up()
        self.assertEqual(r.returncode, 127, r.stderr)
        self.assertIn("missing cua-driver", r.stderr)
        self.assertIn("appdata", r.stderr)
        self.assertIn("PATH", r.stderr)


if __name__ == "__main__":
    unittest.main()
