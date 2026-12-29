#!/usr/bin/env python3
"""ttyd-serve:印出的分享指令是官方指令、不帶密碼；結束時 ttyd 一起收掉。

假的 ttyd(只睡著)、ss(沒人在聽)放在 PATH 最前面，不起真的 ttyd、不碰 7681。
"""
import re
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TTYD_SERVE = ROOT / "home/dot_local/bin/executable_ttyd-serve"


class TtydServeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        self.pid_file = self.dir / "ttyd.pid"
        for name, body in (("ttyd", f"echo $$ > {self.pid_file}; exec sleep 30"), ("ss", "exit 0")):
            (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
            (bin_dir / name).chmod(0o755)
        env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(self.dir)}
        self.proc = subprocess.Popen(["bash", str(TTYD_SERVE), "true"], env=env, text=True,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.proc.kill)
        self.out = ""
        for line in self.proc.stdout:
            self.out += line
            if "cloudflared" in line:
                break

    def test_prints_official_share_commands_without_the_password(self):
        pw = re.search(r"密碼 (\S+)", self.out).group(1)
        self.assertIn("  tailscale funnel --https=10000 7681\n", self.out)
        self.assertIn("  cloudflared tunnel --url http://localhost:7681\n", self.out)
        self.assertEqual(self.out.count(pw), 1)

    def test_ttyd_is_gone_when_ttyd_serve_exits(self):
        pid = int(self.pid_file.read_text())
        self.proc.send_signal(signal.SIGTERM)
        self.proc.wait(timeout=10)
        for _ in range(50):
            if not Path(f"/proc/{pid}").exists():
                return
            time.sleep(0.1)
        self.fail("ttyd 還在")


if __name__ == "__main__":
    unittest.main()
