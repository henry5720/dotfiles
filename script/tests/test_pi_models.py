"""Pi 的動態 model discovery；不連外、不讀取真實 credential。"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


class PiModelDiscoveryTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "需要 Node.js 22.19+（與 Pi 相同）")
    def test_provider_discovery(self):
        version = subprocess.check_output(["node", "--version"], text=True).strip().lstrip("v")
        if tuple(map(int, version.split(".")[:2])) < (22, 19):
            self.skipTest("需要 Node.js 22.19+（與 Pi 相同）")
        result = subprocess.run(
            ["node", "--experimental-strip-types", "--test", "script/tests/pi_codex_models.mjs"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
