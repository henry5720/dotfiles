#!/usr/bin/env python3
"""mise 全域 Task `forward`(#517):別台的 port 轉到這台 127.0.0.1。真 mise、暫時家目錄、假 ssh(只記參數)。"""
import os
import shutil
import unittest

from test_mise_tasks import MiseHome, load_tasks


class ForwardTest(MiseHome):
    def setUp(self):
        super().setUp()
        # PATH 沒有真的 ssh:測試絕不連到任何一台
        for tool in ("sh", "cat"):
            os.symlink(shutil.which(tool), self.bin / tool)
        self.env["PATH"] = str(self.bin)
        self.log = self.dir / "ssh.log"

    def fake_ssh(self):
        ssh = self.bin / "ssh"
        ssh.write_text(f'#!/bin/sh\nprintf \'%s\\n\' "$*" >> {self.log}\n')
        ssh.chmod(0o755)

    def forward(self, *args):
        return self.mise("-C", str(self.home), "run", "forward", *args)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_binds_127_0_0_1_only_and_defaults_local_port_to_remote(self):
        self.fake_ssh()
        r = self.forward("desktop", "9222")
        self.assertEqual(r.returncode, 0, r.stderr)
        (call,) = self.calls()
        self.assertIn("-L 127.0.0.1:9222:127.0.0.1:9222", call)
        self.assertTrue(call.endswith("-- desktop"), call)
        self.assertIn("ExitOnForwardFailure=yes", call)
        for bad in ("0.0.0.0", "-g", "-R", "*:"):
            self.assertNotIn(bad, call)

    def test_local_port_can_differ(self):
        self.fake_ssh()
        r = self.forward("desktop", "9222", "--local-port", "18001")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("-L 127.0.0.1:18001:127.0.0.1:9222", self.calls()[0])

    def test_missing_host_or_port_fails_without_connecting(self):
        self.fake_ssh()
        for args in ((), ("desktop",)):
            with self.subTest(args=args):
                r = self.forward(*args)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("<port>" if args else "<host>", r.stderr)
        self.assertEqual(self.calls(), [])

    def test_bad_host_or_port_is_rejected_before_connecting(self):
        self.fake_ssh()
        for args in (("desktop", "abc"), ("desktop", "0"), ("desktop", "70000"), ("-oProxyCommand=x", "9222"),
                     ("a;b", "9222"), ("desktop", "9222", "--local-port", "x")):
            with self.subTest(args=args):
                self.assertEqual(self.forward(*args).returncode, 2)
        self.assertEqual(self.calls(), [])

    def test_missing_ssh_names_the_tool(self):
        r = self.forward("desktop", "9222")
        self.assertEqual(r.returncode, 127, r.stderr)
        self.assertIn("缺 ssh", r.stderr)

    def test_windows_version_is_ascii_local_only_and_checks_ssh(self):
        win = "\n".join(load_tasks()["forward"]["run_windows"])
        self.assertTrue(win.isascii())
        self.assertIn("missing ssh", win)
        self.assertIn("-L 127.0.0.1:", win)
        self.assertNotIn("0.0.0.0", win)
        # cmd 的 > 是轉向:訊息裡不能有沒跳脫的
        self.assertNotIn("->", win)


if __name__ == "__main__":
    unittest.main()
