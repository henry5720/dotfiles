"""遠端工具私人配置：age 解密、部署條件與權限；只使用臨時金鑰與假資料。"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ".config/remote-access/services.yaml"
FAKE_CONFIG = "services:\n  cua:\n    mode: herdr\n"


@unittest.skipUnless(shutil.which("chezmoi"), "需要 chezmoi")
class RemoteAccessConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.source = self.root / "source"
        self.source.mkdir()
        # 只複製部署所需的 ignore、template 與資料；沒有安裝 scripts 或 externals。
        for folder in (".chezmoitemplates", ".chezmoidata"):
            shutil.copytree(ROOT / "home" / folder, self.source / folder)
        shutil.copyfile(ROOT / "home/.chezmoiignore", self.source / ".chezmoiignore")
        source_target = "dot_config/private_remote-access/private_services.yaml.tmpl"
        path = self.source / source_target
        path.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "home" / source_target, path)
        self.key = self.root / "identity.txt"
        self.run_cmd("chezmoi", "age-keygen", "-o", str(self.key))
        recipient = re.search(r"^# public key: (\S+)$", self.key.read_text(), re.M).group(1)
        self.config = self.root / "chezmoi.toml"
        self.config_text = f'encryption = "age"\n[age]\nidentity = {json.dumps(str(self.key))}\nrecipient = {json.dumps(recipient)}\n'
        self.config.write_text(self.config_text)
        ciphertext = self.run_cmd("chezmoi", "--config", str(self.config), "encrypt", input=FAKE_CONFIG).stdout
        self.encrypted = self.source / ".remote-access-services.age"
        self.encrypted.write_text(ciphertext)

    def run_cmd(self, *args, **kwargs):
        return subprocess.run(args, capture_output=True, text=True, check=True, **kwargs)

    def chezmoi(self, *args, tools=None, os_name="linux", check=True):
        data = {"tools": ["agent-config"] if tools is None else tools,
                "chezmoi": {"os": os_name, "homeDir": str(self.home)}}
        return subprocess.run(["chezmoi", "--no-tty", "--source", str(self.source),
                               "--config", str(self.config), "--destination", str(self.home),
                               "--override-data", json.dumps(data), *args],
                              capture_output=True, text=True, check=check)

    def test_trusted_controller_deploys_identical_plaintext(self):
        for os_name in ("linux", "darwin", "windows"):
            with self.subTest(os=os_name):
                managed = self.chezmoi("managed", os_name=os_name).stdout.splitlines()
                self.assertIn(TARGET, managed)
                self.assertNotIn(".remote-access-services.age", managed)
                self.chezmoi("apply", os_name=os_name)
                self.assertEqual((self.home / TARGET).read_text(), FAKE_CONFIG)
        if os.name != "nt":
            self.assertEqual((self.home / TARGET).stat().st_mode & 0o777, 0o600)
            self.assertEqual((self.home / TARGET).parent.stat().st_mode & 0o777, 0o700)

    def test_no_identity_or_missing_key_skips_and_preserves_existing_target(self):
        target = self.home / TARGET
        target.parent.mkdir(parents=True)
        target.write_text("existing private configuration\n")
        for config in ("", f'[age]\nidentity = {json.dumps(str(self.root / "missing-key"))}\n'):
            self.config.write_text(config)
            for os_name in ("linux", "darwin", "windows"):
                with self.subTest(config=config, os=os_name):
                    self.assertNotIn(TARGET, self.chezmoi("managed", os_name=os_name).stdout.splitlines())
                    self.chezmoi("apply", os_name=os_name)
                    self.assertEqual(target.read_text(), "existing private configuration\n")

    def test_unselected_tool_or_missing_ciphertext_skips_target(self):
        self.assertNotIn(TARGET, self.chezmoi("managed", tools=[]).stdout.splitlines())
        self.encrypted.unlink()
        self.assertNotIn(TARGET, self.chezmoi("managed").stdout.splitlines())
        self.chezmoi("apply")
        self.assertFalse((self.home / TARGET).exists())

    def test_bad_ciphertext_fails_instead_of_erasing_existing_file(self):
        target = self.home / TARGET
        target.parent.mkdir(parents=True)
        target.write_text("existing private configuration\n")
        self.encrypted.write_text("not an age ciphertext\n")
        result = self.chezmoi("apply", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(target.read_text(), "existing private configuration\n")


if __name__ == "__main__":
    unittest.main()
