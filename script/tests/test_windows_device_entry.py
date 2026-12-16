#!/usr/bin/env python3
"""原生入口的渲染契約；真正的 OpenCode spawn 由 Windows fixture 驗證。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_render_snapshot import ENVS, Renderer


class WindowsDeviceEntryRenderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.renderer = Renderer(self.tmp.name)

    def render(self, entry="remote-access", uv=r"C:\工具 空白\uv.exe", source=r"D:\來源 空白\skillshare"):
        # includeTemplate 的公開輸入就是 source writer 的絕對路徑契約。
        values = {"entry": entry, "uv": uv, "source": source}
        args = " ".join(json.dumps(k) + " " + json.dumps(v, ensure_ascii=False) for k, v in values.items())
        return self.renderer.run(ENVS["windows"], "execute-template",
                                 '{{ includeTemplate "windows-device-launcher" (dict ' + args + ') }}')

    def test_remote_entry_preserves_contract_and_original_arguments(self):
        out = self.render()
        expected = ('"C:\\工具 空白\\uv.exe" run --quiet --no-project --python ">=3.11" '
                    '--with-requirements "D:\\來源 空白\\skillshare\\skills\\remote-access\\scripts\\requirements-mcp.txt" '
                    'python -B "D:\\來源 空白\\skillshare\\skills\\remote-access\\scripts\\remote-access" %*')
        self.assertIn(expected, out)
        self.assertIn("exit /b %errorlevel%", out)
        self.assertIn("setlocal DisableDelayedExpansion", out)
        self.assertNotIn("windows-mcp.exe", out)
        self.assertNotIn("mcp==", out)
        self.assertNotIn("PyYAML==", out)

    def test_device_entry_uses_same_source_requirements(self):
        out = self.render("device-access")
        self.assertIn(r"\skills\device-access\scripts\device-access", out)
        self.assertIn(r"\skills\remote-access\scripts\requirements-mcp.txt", out)
        self.assertNotIn(r"\skills\device-access\scripts\requirements", out)

    def test_non_absolute_or_shell_interpolated_paths_fail_closed(self):
        for bad in ("uv.exe", r"%LOCALAPPDATA%\uv.exe", "C:\\bad\nuv.exe", r"C:\bad%PATH%\uv.exe"):
            with self.subTest(path=bad), self.assertRaises(RuntimeError):
                self.render(uv=bad)


if __name__ == "__main__":
    unittest.main()
