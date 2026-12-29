#!/usr/bin/env python3
"""mise 全域 Tasks(#490):用這台的真 mise 跑 repo 裡那份 tasks.toml,家目錄是暫時的,不碰真的 ~/.config/mise。

全域任務一律用 `mise -C $HOME run <任務>` 叫,原因見 docs/tools/mise.md〈坑〉。
"""
import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TASKS = ROOT / "home/dot_config/mise/conf.d/tasks.toml"
MISE = shutil.which("mise")
# 有 pwsh 才跑 find_cua 的 PowerShell(假的 cua-driver);Linux 可用 POWERSHELL_TEST_EXE 指 portable pwsh
PWSH = os.environ.get("POWERSHELL_TEST_EXE") or shutil.which("pwsh")


def load_tasks():
    with open(TASKS, "rb") as f:
        return tomllib.load(f)["tasks"]


def find_cua_powershell():
    """cua:remote 送到 Windows 去的「找 cua-driver」那段。"""
    run = load_tasks()["cua:remote"]["run"]
    return run.split("find_cua=$(cat <<'PS'\n", 1)[1].split("\nPS\n", 1)[0]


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
        for tool in ("sh", "sed", "iconv", "base64", "tr", "cat", "tail", "date", "cp", "grep"):
            os.symlink(shutil.which(tool), self.bin / tool)
        self.env["PATH"] = str(self.bin)
        self.log = self.dir / "ssh.log"

    LIST_CODE = r'{"id":"cli:workspace:list","result":{"type":"workspace_list","workspaces":[{"focused":true,"label":"code","number":1,"workspace_id":"w1"}]}}'
    LIST_CUA = r'{"id":"cli:workspace:list","result":{"type":"workspace_list","workspaces":[{"focused":true,"label":"code","number":1,"workspace_id":"w1"},{"focused":false,"label":"cua","number":2,"workspace_id":"w3"},{"focused":false,"label":"cua-up","number":3,"workspace_id":"w4"}]}}'

    def fake_ssh(self, pane_text, create=None, unreachable=False, herdr_missing=False, server_down=False,
                 timeout=False, workspaces=None):
        """假的 ssh:記下每次的參數;照 herdr 子指令回固定內容。

        unreachable:連不上(ssh 自己 exit 255);herdr_missing:那台叫不到 herdr;
        server_down:herdr 在、server 沒在跑;timeout:wait-output 等不到結尾標記;
        workspaces:workspace list 回的內容(預設只有 code)。
        pane_text 可以是串列:第 N 次 workspace create 之後讀到第 N 個(超過就用最後一個)。
        """
        texts = [pane_text] if isinstance(pane_text, str) else pane_text
        for i, t in enumerate(texts, 1):
            (self.dir / f"pane.{i}.txt").write_text(t)
        (self.dir / "pane.last.txt").write_text(texts[-1])
        (self.dir / "list.json").write_text(self.LIST_CODE if workspaces is None else workspaces)
        (self.dir / "create.json").write_text(self.CREATE if create is None else create)
        ssh = self.bin / "ssh"
        ssh.write_text(f"""#!/bin/sh
printf '%s\\n' "$*" >> {self.log}
{"echo 'ssh: Could not resolve hostname' >&2; exit 255" if unreachable else ""}
{"echo herdr: not recognized >&2; exit 1" if herdr_missing else ""}
case "$*" in
  *"herdr --version"*) echo herdr 0.9.5 ;;
  *"workspace list"*) {"echo 'herdr server is not running' >&2; exit 1" if server_down else f"cat {self.dir}/list.json"} ;;
  *"workspace create"*) {"echo 'herdr server is not running' >&2; exit 1" if server_down else f"cat {self.dir}/create.json"} ;;
  *"wait-output"*) {"exit 1" if timeout else ":"} ;;
  *"pane read"*) n=$(grep -c 'workspace create' {self.log}); f={self.dir}/pane.$n.txt; [ -f "$f" ] || f={self.dir}/pane.last.txt; cat "$f" ;;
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

    def test_screenshot_only_for_call_is_checked_before_connecting(self):
        self.fake_ssh("")
        r = self.remote("desktop", "ps", "--screenshot", "x.png")
        self.assertEqual(r.returncode, 2, r.stderr)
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
        self.assertIn("herdr workspace list", calls[0])
        self.assertIn("herdr workspace create --label cua-ps", calls[1])
        self.assertEqual(calls[-1], "-n desktop herdr workspace close w5")

    # ===============================================================
    # up / ps / down:Driver 的壽命綁在 label 為 cua 的 herdr workspace
    # ===============================================================
    OFF = "CUA-TASK-BEGIN\nCua Driver daemon is not running\nCUA-TASK-EXIT=1\n"
    ON = "CUA-TASK-BEGIN\nCua Driver daemon is running\npid: 4242\nCUA-TASK-EXIT=0\n"
    # down 等 status 變 not running:exit 0 = 收乾淨了,1 = 等不到
    GONE = "CUA-TASK-BEGIN\nCua Driver daemon is not running\nCUA-TASK-EXIT=0\n"
    STILL = "CUA-TASK-BEGIN\nCua Driver daemon is running\npid: 4242\nCUA-TASK-EXIT=1\n"

    def creates(self):
        return [c for c in self.ssh_calls() if "workspace create" in c]

    def test_up_opens_a_cua_workspace_and_runs_serve_in_the_foreground(self):
        # 第 1 次 create = 查 status 的臨時 workspace,第 2 次 = cua,第 3 次 = 等 running 的臨時 workspace
        self.fake_ssh([self.OFF, "", self.ON])
        r = self.remote("desktop", "up")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("pid: 4242", r.stdout)
        self.assertIn("started in herdr workspace cua", r.stdout)
        self.assertEqual([c.split("--label ")[1].split()[0] for c in self.creates()], ["cua-up", "cua", "cua-up"])
        runs = [c for c in self.ssh_calls() if "herdr pane run" in c]
        serve = base64.b64decode(runs[1].split("-EncodedCommand ", 1)[1].rstrip('"')).decode("utf-16-le")
        self.assertTrue(serve.endswith("if ($cua) { & $cua serve }"), serve)
        self.assertNotIn("Start-Process", serve)
        # 兩個臨時 workspace 關了,cua 那個留著
        closes = [c for c in self.ssh_calls() if "workspace close" in c]
        self.assertEqual(len(closes), 2)
        self.assertEqual(self.ssh_calls()[-1], "-n desktop herdr workspace close w5")

    def test_up_does_not_reopen_when_cua_workspace_exists(self):
        self.fake_ssh(self.ON, workspaces=self.LIST_CUA)
        r = self.remote("desktop", "up")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("pid: 4242", r.stdout)
        self.assertIn("已經開著(w3)", r.stdout)
        self.assertFalse(any("--label cua " in c or c.endswith("--label cua") for c in self.creates()))
        self.assertFalse(any("pane run" in c and "serve" in c for c in self.ssh_calls()))

    def test_up_replaces_a_cua_workspace_without_a_driver(self):
        # herdr server 重啟後還原的空 workspace:第 1 次 create 等 Driver(沒等到),之後照一般的 up
        self.fake_ssh([self.OFF, self.OFF, "", self.ON], workspaces=self.LIST_CUA)
        r = self.remote("desktop", "up")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("started in herdr workspace cua", r.stdout)
        self.assertEqual([c.split("--label ")[1].split()[0] for c in self.creates()], ["cua-up", "cua-up", "cua", "cua-up"])
        self.assertIn("Start-Sleep", self.sent_powershell())  # 等過才判定
        self.assertEqual(sum(c.endswith("workspace close w3") for c in self.ssh_calls()), 1)

    def test_up_does_not_take_over_a_driver_started_by_someone_else(self):
        self.fake_ssh(self.ON)
        r = self.remote("desktop", "up")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("already running, not started by this task", r.stdout)
        self.assertEqual(len(self.creates()), 1)  # 只有查 status 的臨時 workspace,沒開 cua
        self.assertEqual(self.ssh_calls()[-1], "-n desktop herdr workspace close w5")

    def test_up_reports_and_closes_the_workspace_when_serve_does_not_come_up(self):
        # 假 ssh 的 pane read 只看 create 次數,cua pane 的輸出和第 3 次的臨時 workspace 共用同一份
        self.fake_ssh([self.OFF, "", "CUA-TASK-BEGIN\nserve exited: boom\nCUA-TASK-EXIT=1\n"])
        r = self.remote("desktop", "up")
        self.assertEqual(r.returncode, 1)
        self.assertIn("沒在 15 秒內起來", r.stderr)
        self.assertIn("serve exited: boom", r.stderr)
        self.assertEqual(self.ssh_calls()[-1], "-n desktop herdr workspace close w5")

    def test_up_with_missing_cua_driver_does_not_open_a_cua_workspace(self):
        self.fake_ssh("CUA-TASK-BEGIN\nmissing cua-driver: nowhere\nCUA-TASK-EXIT=127\n")
        r = self.remote("desktop", "up")
        self.assertEqual(r.returncode, 127)
        self.assertIn("missing cua-driver", r.stdout)
        self.assertEqual(len(self.creates()), 1)

    def test_down_closes_only_the_cua_workspace(self):
        self.fake_ssh(self.GONE, workspaces=self.LIST_CUA)
        r = self.remote("desktop", "down")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("closed herdr workspace cua (w3)", r.stdout)
        closes = [c for c in self.ssh_calls() if "workspace close" in c]
        self.assertEqual(closes, ["-n desktop herdr workspace close w3", "-n desktop herdr workspace close w5"])
        self.assertNotIn("stop", self.sent_powershell())

    def test_down_without_a_cua_workspace_touches_nothing(self):
        self.fake_ssh(self.ON)
        r = self.remote("desktop", "down")
        self.assertEqual(r.returncode, 1)
        self.assertIn("沒有 label 為 cua 的 workspace", r.stderr)
        self.assertIn("stop --expected-pid", r.stderr)
        self.assertEqual(len(self.ssh_calls()), 1)  # 只問了 workspace list

    def test_down_says_so_when_the_driver_is_still_running_after_closing(self):
        self.fake_ssh(self.STILL, workspaces=self.LIST_CUA)
        r = self.remote("desktop", "down")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Driver 還在跑", r.stderr)

    def test_ps_shows_status_and_whether_the_cua_workspace_is_open(self):
        self.fake_ssh(self.ON, workspaces=self.LIST_CUA)
        r = self.remote("desktop", "ps")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Cua Driver daemon is running", r.stdout)
        self.assertIn("herdr workspace cua: 開著(w3)", r.stdout)
        self.fake_ssh(self.ON)
        r = self.remote("desktop", "ps")
        self.assertIn("herdr workspace cua: 沒有", r.stdout)
        self.assertIn("別人起的", r.stdout)
        self.fake_ssh(self.OFF)
        r = self.remote("desktop", "ps")
        self.assertEqual(r.returncode, 1)
        self.assertIn("herdr workspace cua: 沒有", r.stdout)
        self.assertNotIn("別人起的", r.stdout)

    def test_find_cua_part_is_sent_with_every_action(self):
        # 找 cua-driver 的那段(官方路徑、PATH、缺了報 127)
        self.fake_ssh(self.OFF)
        self.remote("desktop", "ps")
        self.assertIn("Get-Command cua-driver", find_cua_powershell())
        self.assertIn(find_cua_powershell(), self.sent_powershell())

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
        r = self.remote("desktop", "ps")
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
        self.assertIn("-n desktop herdr workspace close w5", calls)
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
    def test_cua_up_is_gone(self):
        self.assertNotIn("cua:up", load_tasks())
        self.assertIn("cua-driver serve", load_tasks()["cua:remote"]["run_windows"])


@unittest.skipUnless(PWSH, "這台沒有 pwsh(可設 POWERSHELL_TEST_EXE);找 cua-driver 那段 PowerShell 只在 Windows 實機驗完整路徑")
class FindCuaPowerShellTest(unittest.TestCase):
    """送到 Windows 的「找 cua-driver」那段用真 pwsh 跑,找不到的路徑不需要 Windows。"""

    def test_missing_cua_driver_exits_127_and_says_where_it_looked(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "LOCALAPPDATA": str(Path(tmp) / "appdata")}
            r = subprocess.run([PWSH, "-NoProfile", "-Command", find_cua_powershell() + "; exit $c"],
                               env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 127, r.stderr)
        self.assertIn("missing cua-driver", r.stderr)
        self.assertIn("appdata", r.stderr)
        self.assertIn("PATH", r.stderr)


if __name__ == "__main__":
    unittest.main()
