"""e2e 用實際 target 架構渲染,Termux 在建置前探測原生映像。"""
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_render_snapshot import Renderer

ROOT = Path(__file__).resolve().parents[2]


class E2EPlatformTest(unittest.TestCase):
    def run_shell(self, script):
        return subprocess.run(["bash", "-c", 'source "$1/script/tests/e2e.sh"; ' + script,
                               "test", str(ROOT)], capture_output=True, text=True)

    def mock(self, engine="aarch64", image="arm64", runtime="aarch64", run_rc=0):
        return f'''
        docker() {{
          echo "DOCKER $1" >&2
          case "$1" in
            info) echo {engine} ;;
            pull) return 0 ;;
            image) echo {image} ;;
            run) echo {runtime}; return {run_rc} ;;
            *) echo "unexpected docker $*" >&2; return 99 ;;
          esac
        }};
        '''

    def test_ubuntu_render_uses_target_not_host_arch(self):
        for engine, image, runtime in [("aarch64", "arm64", "aarch64"),
                                       ("x86_64", "amd64", "x86_64")]:
            with self.subTest(image=image):
                p = self.run_shell(self.mock(engine, image, runtime) +
                                   'TARGET=ubuntu; prepare_target >&2; echo "$CTR_ENV"')
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(json.loads(p.stdout)["chezmoi"]["arch"], image)

    def test_ubuntu_build_uses_the_probed_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture = Path(tmp) / "Dockerfile"
            p = self.run_shell(self.mock() +
                               'TARGET=ubuntu; prepare_target >&2; '
                               f'CAPTURE={capture}; '
                               'docker() { if [ "$1" = build ]; then cp /dev/stdin "$CAPTURE"; fi; }; '
                               'make_fixtures() { :; }; setup_ubuntu; echo "$BASE_IMAGE"')
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("FROM " + p.stdout.strip(), capture.read_text().splitlines())

    def test_source_preserves_shell_options_and_does_not_call_docker(self):
        p = subprocess.run(["bash", "-c",
                            'before=$-; pipefail=$(set -o | grep "^pipefail"); '
                            'docker() { echo "unexpected docker" >&2; return 99; }; '
                            'source "$1/script/tests/e2e.sh"; '
                            '[ "$before" = "$-" ] && [ "$pipefail" = "$(set -o | grep "^pipefail")" ]',
                            "test", str(ROOT)], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("unexpected docker", p.stderr)

    def test_termux_selects_native_tag(self):
        p = self.run_shell(self.mock() +
                           'TARGET=termux; prepare_target >&2; echo "$BASE_IMAGE"')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), "termux/termux-docker:aarch64")

    def test_termux_mismatch_is_unsupported_before_run_or_build(self):
        p = self.run_shell(self.mock(image="amd64") +
                           'TARGET=termux; prepare_target; exit $?')
        self.assertEqual(p.returncode, 77, p.stderr + p.stdout)
        self.assertIn("unsupported", p.stdout + p.stderr)
        self.assertNotIn("DOCKER run", p.stderr)
        self.assertNotIn("DOCKER build", p.stderr)

    def test_termux_exec_format_error_is_unsupported(self):
        p = self.run_shell(self.mock(runtime="'exec /entrypoint.sh: exec format error'", run_rc=255) +
                           'TARGET=termux; prepare_target; exit $?')
        self.assertEqual(p.returncode, 77, p.stderr + p.stdout)
        self.assertIn("exec format error", p.stderr)
        self.assertIn("unsupported", p.stdout)

    def test_termux_runtime_errors_are_fail_not_unsupported(self):
        for rc, output in [(255, "aarch64"),
                           (255, "permission denied"),
                           (125, "Cannot connect to the Docker daemon"),
                           (127, "exec /entrypoint.sh: no such file or directory"),
                           (1, "bootstrap failed")]:
            with self.subTest(rc=rc, output=output):
                p = self.run_shell(self.mock(runtime=repr(output), run_rc=rc) +
                                   'TARGET=termux; prepare_target; exit $?')
                self.assertEqual(p.returncode, 1, p.stderr + p.stdout)
                self.assertIn(output, p.stderr)
                self.assertNotIn("unsupported", p.stdout)

    def test_pull_failure_is_failure_not_unsupported(self):
        p = self.run_shell('docker() { if [ "$1" = info ]; then echo aarch64; '
                           'else echo "connection refused" >&2; return 1; fi; }; '
                           'TARGET=termux; prepare_target; exit $?')
        self.assertNotIn(p.returncode, (0, 77))

    def test_missing_native_manifest_is_unsupported(self):
        p = self.run_shell('docker() { if [ "$1" = info ]; then echo aarch64; '
                           'else echo "manifest unknown" >&2; return 1; fi; }; '
                           'TARGET=termux; prepare_target; exit $?')
        self.assertEqual(p.returncode, 77, p.stderr + p.stdout)

    def test_ubuntu_runtime_mismatch_is_fail(self):
        p = self.run_shell(self.mock(runtime="x86_64") +
                           'TARGET=ubuntu; prepare_target; exit $?')
        self.assertEqual(p.returncode, 1, p.stderr + p.stdout)

    def test_arm_full_excludes_chrome_but_amd64_keeps_it(self):
        for engine, arch, runtime in [("aarch64", "arm64", "aarch64"),
                                     ("x86_64", "amd64", "x86_64")]:
            p = self.run_shell(self.mock(engine, arch, runtime) +
                               'TARGET=ubuntu; prepare_target >&2; echo "$UBUNTU_FULL"; menu_labels')
            self.assertEqual(p.returncode, 0, p.stderr)
            full, *labels = p.stdout.splitlines()
            chrome = next(line for line in labels if line.startswith("headless-chrome "))
            self.assertEqual("headless-chrome" in full.split("/"), arch == "amd64")
            self.assertEqual("裝不了" in chrome, arch == "arm64")

    def test_unsupported_main_exits_before_build_and_does_not_claim_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            docker = Path(tmp) / "docker"
            calls = Path(tmp) / "calls"
            docker.write_text('#!/bin/sh\nprintf "%s\\n" "$1" >> "$CALLS"\n'
                              'if [ "$1" = info ]; then echo riscv64; else exit 99; fi\n')
            docker.chmod(0o755)
            p = subprocess.run(["bash", str(ROOT / "script/tests/e2e.sh"), "termux"],
                               env=os.environ | {"PATH": tmp + ":" + os.environ["PATH"],
                                                 "CALLS": str(calls)}, capture_output=True, text=True)
            self.assertEqual(p.returncode, 77, p.stderr + p.stdout)
            self.assertEqual(calls.read_text().splitlines(), ["info"])
            self.assertIn("unsupported", p.stdout)
            self.assertNotIn("全部通過", p.stdout)

    def test_linux_full_only_excludes_two_windows_only_tools(self):
        p = self.run_shell('printf "%s\\n%s\\n" "$FULL_TOOLS" "$LINUX_FULL"')
        self.assertEqual(p.returncode, 0, p.stderr)
        all_tools, linux = [line.split("/") for line in p.stdout.splitlines()]
        windows_only = {"windows-mcp", "cua-driver"}
        self.assertTrue(windows_only <= set(all_tools))
        self.assertEqual(linux, [t for t in all_tools if t not in windows_only])

    def test_windows_full_keeps_two_windows_only_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = Renderer(tmp)
            menu = r.menu("windows")
            config = tomllib.loads(r.init("windows", "full", menu))
        self.assertTrue({"windows-mcp", "cua-driver"} <= set(config["data"]["tools"]))
        for name in ("windows-mcp", "cua-driver"):
            label = next(line for line in menu.splitlines() if line.startswith(name + " "))
            self.assertNotIn("裝不了", label)

    def test_explicit_amd64_menu_still_checks_chrome_support(self):
        p = self.run_shell('CTR_ENV=\'{"chezmoi":{"os":"linux","arch":"arm64",'
                           '"kernel":{"osrelease":"6.8-e2e"},"osRelease":{"id":"ubuntu","idLike":"debian"}}}\'; '
                           'menu_labels \'{"chezmoi":{"arch":"amd64"}}\'')
        self.assertEqual(p.returncode, 0, p.stderr)
        chrome = next(line for line in p.stdout.splitlines() if line.startswith("headless-chrome "))
        self.assertNotIn("裝不了", chrome)
