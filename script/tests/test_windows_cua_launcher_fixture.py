"""只驗 scratch 腳本與 uv stand-in；不把這些測試當作 Windows 程序生命週期證據。"""
import ast
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import windows_cua_launcher_fixture as fixture


class CuaFixtureTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.requirements = Path(scratch.name) / "requirements.txt"
        self.requirements.write_text("", encoding="ascii")

    def test_generated_scripts_parse(self):
        ast.parse(fixture.UV)
        ast.parse(fixture.ENTRY)
        self.assertTrue(fixture.UV.isascii())
        self.assertTrue(fixture.ENTRY.isascii())

    def test_early_exit_reports_only_bounded_child_output(self):
        from unittest.mock import Mock
        child = Mock()
        child.poll.return_value = 37
        child.returncode = 37
        child.communicate.return_value = ("x" * 10000, "fixture error")
        missing = Mock()
        missing.exists.return_value = False
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            with self.assertRaisesRegex(RuntimeError, "exited before"):
                fixture.await_ready(missing, child)
        report = json.loads(output.getvalue())
        self.assertEqual(report, {"phase": "early-exit", "exit": 37,
                                  "stdout": "x" * 8192, "stderr": "fixture error"})
        child.communicate.assert_called_once_with(timeout=5)

    def test_early_exit_pipe_timeout_is_bounded(self):
        from unittest.mock import Mock
        child = Mock()
        child.poll.return_value = 37
        child.communicate.side_effect = subprocess.TimeoutExpired("fixture", 5)
        missing = Mock()
        missing.exists.return_value = False
        with self.assertRaisesRegex(RuntimeError, "inherited pipes open"):
            fixture.await_ready(missing, child)

    def test_uv_standin_keeps_entry_and_tail(self):
        tail = ["", "空白 雪", 'a"b', "trailing\\", "&|%!"]
        args = ["run", "--quiet", "--no-project", "--python", ">=3.11", "--with-requirements",
                str(self.requirements), "python", "-B", "entry", *tail]
        # 同一檔案的另一種拼法可接受；Windows TEMP 常有 8.3 路徑。
        alias = str(self.requirements.parent) + os.sep + "." + os.sep + self.requirements.name
        with patch.object(sys, "argv", args), patch.dict(os.environ, FIXTURE_REQUIREMENTS=alias):
            with patch("subprocess.run") as execute:
                execute.return_value.returncode = 37
                with self.assertRaises(SystemExit) as exited:
                    exec(fixture.UV, {})
                self.assertEqual(exited.exception.code, 37)
                execute.assert_called_once_with([sys.executable, "-B", "entry", *tail], check=False)

    def test_uv_standin_waits_for_child_and_preserves_exit(self):
        script = self.requirements.with_name("run")
        script.write_text(fixture.UV, encoding="ascii")
        child = self.requirements.with_name("child.py")
        marker = self.requirements.with_name("finished")
        child.write_text("import pathlib,sys,time\ntime.sleep(0.25)\n"
                         "pathlib.Path(sys.argv[1]).write_text('done')\nsys.exit(37)\n", encoding="ascii")
        result = subprocess.run([sys.executable, str(script), "--quiet", "--no-project", "--python", ">=3.11",
                                 "--with-requirements", str(self.requirements), "python", "-B", str(child),
                                 str(marker)], env={**os.environ, "FIXTURE_REQUIREMENTS": str(self.requirements)},
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 37, result.stderr)
        self.assertEqual(marker.read_text(), "done")
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")

    def test_uv_standin_rejects_different_requirements_file(self):
        other = self.requirements.with_name("foreign.txt")
        other.write_text("", encoding="ascii")
        args = ["run", "--quiet", "--no-project", "--python", ">=3.11", "--with-requirements",
                str(other), "python", "-B", "entry"]
        with patch.object(sys, "argv", args), patch.dict(
                os.environ, FIXTURE_REQUIREMENTS=str(self.requirements)):
            with patch("subprocess.run") as execute:
                with self.assertRaises(AssertionError):
                    exec(fixture.UV, {})
                execute.assert_not_called()

    def test_uv_standin_rejects_different_contract(self):
        with patch.object(sys, "argv", ["run", "--unexpected"]), patch.dict(
                os.environ, FIXTURE_REQUIREMENTS="requirements.txt"):
            with patch("subprocess.run") as execute:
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
