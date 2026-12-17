"""只驗 scratch 腳本與 uv stand-in；不把這些測試當作 Windows 程序生命週期證據。"""
import ast
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import windows_cua_launcher_fixture as fixture


class CuaFixtureTest(unittest.TestCase):
    def test_generated_scripts_parse(self):
        ast.parse(fixture.UV)
        ast.parse(fixture.ENTRY)
        self.assertTrue(fixture.UV.isascii())
        self.assertTrue(fixture.ENTRY.isascii())

    def test_uv_standin_keeps_entry_and_tail(self):
        tail = ["", "空白 雪", 'a"b', "trailing\\", "&|%!"]
        args = ["run", "--quiet", "--no-project", "--python", ">=3.11", "--with-requirements",
                "requirements.txt", "python", "-B", "entry", *tail]
        with patch.object(sys, "argv", args), patch.dict(os.environ, FIXTURE_REQUIREMENTS="requirements.txt"):
            with patch("os.execv") as execute:
                exec(fixture.UV, {})
                execute.assert_called_once_with(sys.executable, [sys.executable, "-B", "entry", *tail])

    def test_uv_standin_rejects_different_contract(self):
        with patch.object(sys, "argv", ["run", "--unexpected"]), patch.dict(
                os.environ, FIXTURE_REQUIREMENTS="requirements.txt"):
            with patch("os.execv") as execute:
                with self.assertRaises(AssertionError):
                    exec(fixture.UV, {})
                execute.assert_not_called()

    @unittest.skipIf(os.name == "nt", "Windows 另跑真生命週期；這裡只驗非 Windows 不假裝 pass")
    def test_non_windows_fails_instead_of_skipping(self):
        result = subprocess.run([sys.executable, str(Path(fixture.__file__)), "--source", "."],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Native Windows required", result.stderr)


if __name__ == "__main__":
    unittest.main()
