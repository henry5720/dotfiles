#!/usr/bin/env python3
"""工具在每個環境的狀態(可裝／不建議／裝不了,spec #271、#272):
選單每台列全部工具、標出原因,預設組合扣掉不建議與裝不了的,裝不了的勾了就略過、apply 最後列出原因。

環境用 --override-data 模擬(WSL、ARM、非 Debian 系、macOS),在 Linux 上直接渲染樣板,不用容器。
真的 init --apply 一台裝不了的工具、看 exit code 與彙整由 e2e 的 ubuntu 目標驗。
"""
import json
import re
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_TEMPLATE = "home/.chezmoi.toml.tmpl"
SCRIPTS = "home/.chezmoiscripts"
RECORDER = "run_onchange_after_record-env-skipped.sh.tmpl"
SUMMARY = "run_after_zz-root-skipped-summary.sh.tmpl"
# 提示文字(要跟 config 樣板一字不差,同 e2e.sh 的 USE_PROMPT、TOOLS_PROMPT)
USE_PROMPT = "用途：按一個字母（full 完整／minimal 精簡：只要 shell 體驗／custom 自訂）"
# 精簡的預設組合(#273,獨立的期望值):只放 shell 體驗
LEAN = ["zsh", "starship", "eza", "fzf", "bat", "ripgrep", "vim", "fastfetch"]
TOOLS_PROMPT = "選裝工具（空白鍵勾選、Enter 確定；用途選錯按 Ctrl+C 重來）"
AGE_PROMPT = "age key（AGE-SECRET-KEY-…，可留空）"
SECRETS = ["--promptString", "git user.name=e2e", "--promptString", "git user.email=e2e@example.com",
           "--promptString", "code-server 密碼=x", "--promptString", "codex-lb API key=x",
           "--promptString", "Context7 API key（可留空）=", "--promptString", "Graphify API key（可留空）=", "--promptString", "Discord bot token，給 discord MCP（可留空）=", "--promptString", "WakaTime API key（可留空）=",
           "--promptString", f"{AGE_PROMPT}="]

WSL = {"chezmoi": {"kernel": {"osrelease": "5.15.167.4-microsoft-standard-WSL2"}}}
ARM = {"chezmoi": {"arch": "arm64"}}
FEDORA = {"chezmoi": {"osRelease": {"id": "fedora", "idLike": ""}}}
MAC = {"chezmoi": {"os": "darwin"}}
# proot Ubuntu:userland 是 Ubuntu,kernel 是 Android 的(proot-distro 不假 /proc/sys/kernel/osrelease)
PROOT = {"chezmoi": {"arch": "arm64", "kernel": {"osrelease": "5.15.123-android14-11-g0a1b2c3d4e5f"}}}
ANDROID = {"chezmoi": {"os": "android"}}
# 這台(跑測試的主機)可能是 WSL 或 ARM:對照組把環境釘成 amd64 的 Ubuntu
UBUNTU = {"chezmoi": {"os": "linux", "arch": "amd64", "kernel": {"osrelease": "6.8.0-1-generic"},
                      "osRelease": {"id": "ubuntu", "idLike": "debian"}}}

# 選單上 headless-chrome 那一行(獨立的期望值,不從樣板算)
HEADLESS_LABEL = "headless-chrome  沒有畫面的 Chrome,給 agent 開網頁"


def merge(a, b):
    out = dict(a)
    for k, v in b.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def menu_tools():
    text = (ROOT / "home/.chezmoitemplates/tool-menu").read_text(encoding="utf-8")
    return [l.split(" ")[0] for l in text.splitlines() if l[:1].isalpha()]


class ToolStatusTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.source = ROOT

    def tearDown(self):
        self.tmp.cleanup()

    def chezmoi(self, env, *args, data=None, stdin=None, check=True, path_prepend=None):
        override = merge(merge(UBUNTU, env), data or {})
        run_env = None
        if path_prepend:
            import os
            run_env = {**os.environ, "PATH": f"{path_prepend}:{os.environ['PATH']}"}
        return subprocess.run([
            "chezmoi", "--no-tty", "--source", str(self.source),
            "--config", str(self.dir / "none.toml"), "--persistent-state", str(self.dir / "state.boltdb"),
            "--override-data", json.dumps(override), *args,
        ], input=stdin, capture_output=True, text=True, check=check, env=run_env)

    def init(self, env, use, picked=None, check=True):
        """全新機器跑 config 樣板:用途選 use,picked 給選單文字(None = 選單直接 Enter)。"""
        flags = [*SECRETS, "--promptChoice", f"{USE_PROMPT}={use[0]}"]
        if picked is not None:
            flags += ["--promptMultichoice", f"{TOOLS_PROMPT}={'/'.join(picked)}"]
        template = (self.source / CONFIG_TEMPLATE).read_text(encoding="utf-8")
        return self.chezmoi(env, "execute-template", "--init", *flags, stdin=template, check=check)

    def init_age(self, key, data=None, check=True, env=None, path_prepend=None):
        """全新機器跑 config 樣板,age key 提示回答 key(其他提示同 init)。"""
        pairs = [SECRETS[i:i + 2] for i in range(0, len(SECRETS), 2)]
        flags = [f for p in pairs if not p[1].startswith(f"{AGE_PROMPT}=") for f in p]
        flags += ["--promptString", f"{AGE_PROMPT}={key}"]
        flags += ["--promptChoice", f"{USE_PROMPT}=m"]
        template = (self.source / CONFIG_TEMPLATE).read_text(encoding="utf-8")
        return self.chezmoi(env or {}, "execute-template", "--init", *flags, data=data, stdin=template, check=check,
                            path_prepend=path_prepend)

    def render(self, env, path, tools):
        template = (self.source / path).read_text(encoding="utf-8")
        return self.chezmoi(env, "execute-template", data={"tools": tools}, stdin=template).stdout

    def tools_line(self, names):
        return "    tools = [" + ", ".join(f'"{n}"' for n in names) + "]"

    # ===============================================================
    # 選單:每台列全部工具,不建議／裝不了的標原因
    # ===============================================================
    def test_wsl_menu_lists_headless_chrome_with_reason(self):
        label = HEADLESS_LABEL + "（裝不了：WSL 不裝 Linux 的 Chrome，查原因到遠端主機做）"
        out = self.init(WSL, "custom", [label]).stdout
        self.assertIn(self.tools_line(["headless-chrome"]), out)

    def test_every_environment_lists_every_tool(self):
        names = menu_tools()
        for name, env in {"ubuntu": {}, "wsl": WSL, "arm": ARM, "fedora": FEDORA, "mac": MAC, "android": ANDROID}.items():
            with self.subTest(env=name):
                out = self.chezmoi(env, "execute-template", stdin='{{ includeTemplate "tool-menu-labels" . }}').stdout
                self.assertEqual([l.split(" ")[0] for l in out.splitlines()], names)

    def test_annotations_per_environment(self):
        # 哪幾項帶標註、標的是哪一種(原因文字由上一個測試與 e2e 對)。windows-mcp 只在 Windows 主機裝(#343)
        expected = {
            "ubuntu": ({}, {"windows-mcp": "裝不了"}),
            "wsl": (WSL, {"headless-chrome": "裝不了", "tailscale": "不建議",
                           "snapserver": "不建議", "earlyoom": "裝不了", "windows-mcp": "裝不了"}),
            "proot": (PROOT, {"headless-chrome": "裝不了", "tailscale": "不建議",
                               "snapserver": "裝不了", "snapclient": "不建議", "earlyoom": "裝不了", "windows-mcp": "裝不了",
                               "openssh-server": "裝不了"}),
            "arm": (ARM, {"headless-chrome": "裝不了", "windows-mcp": "裝不了"}),
            "fedora": (FEDORA, {"headless-chrome": "裝不了", "snapserver": "裝不了",
                                "snapclient": "裝不了", "earlyoom": "裝不了", "windows-mcp": "裝不了",
                                "openssh-server": "裝不了"}),
            "mac": (MAC, {"snapserver": "裝不了",
                          "earlyoom": "裝不了", "windows-mcp": "裝不了", "openssh-server": "裝不了"}),
        }
        for name, (env, marks) in expected.items():
            with self.subTest(env=name):
                out = self.chezmoi(env, "execute-template", stdin='{{ includeTemplate "tool-menu-labels" . }}').stdout
                got = {}
                for line in out.splitlines():
                    for word in ("不建議", "裝不了"):
                        if f"（{word}：" in line:
                            got[line.split(" ")[0]] = word
                self.assertEqual(got, marks)

    # ===============================================================
    # 預設組合扣掉不建議與裝不了的;沒改勾選照樣存用途
    # ===============================================================
    def test_full_skips_unsupported_and_stays_full(self):
        for name, env, dropped in (("wsl", WSL, {"headless-chrome", "tailscale", "snapserver",
                                                 "earlyoom", "windows-mcp"}),
                                   ("proot", PROOT, {"headless-chrome", "tailscale", "snapserver",
                                                     "snapclient", "earlyoom", "windows-mcp", "openssh-server"}),
                                   ("arm", ARM, {"headless-chrome", "windows-mcp"}),
                                   ("fedora", FEDORA, {"headless-chrome", "snapserver", "snapclient",
                                                       "earlyoom", "windows-mcp", "openssh-server"}),
                                   ("mac", MAC, {"snapserver", "earlyoom", "windows-mcp", "openssh-server"})):
            with self.subTest(env=name):
                out = self.init(env, "full").stdout
                self.assertIn('    machineUse = "full"', out)
                self.assertIn(self.tools_line([t for t in menu_tools() if t not in dropped]), out)

    def test_ticking_unsupported_on_top_of_full_saves_custom(self):
        labels = self.chezmoi(WSL, "execute-template", stdin='{{ includeTemplate "tool-menu-labels" . }}').stdout.splitlines()
        out = self.init(WSL, "full", labels).stdout
        self.assertIn('    machineUse = "custom"', out)
        self.assertIn(self.tools_line(menu_tools()), out)

    def test_discouraged_is_labelled_unticked_and_still_installed(self):
        # WSL 的網路借 Windows 那份 Tailscale:選單標不建議、完整不勾,勾了照裝、不記略過
        labels = self.chezmoi(WSL, "execute-template", stdin='{{ includeTemplate "tool-menu-labels" . }}').stdout
        self.assertIn("tailscale        私人 VPN,連自己的機器 [official]（不建議：網路借 Windows 那份 Tailscale（mirrored），"
                      "再裝一份會變成 tailnet 上兩個節點）", labels.splitlines())
        installing = self.chezmoi(WSL, "execute-template", data={"tools": ["tailscale"]},
                                  stdin='{{ includeTemplate "tools-to-install" . }}').stdout
        self.assertEqual(installing, "tailscale")
        self.assertNotIn("skip_env", self.render(WSL, f"{SCRIPTS}/{RECORDER}", ["tailscale"]))
        self.assertIn("tailscale.com/install.sh",
                      self.render(WSL, f"{SCRIPTS}/run_onchange_after_install-tailscale.sh.tmpl", ["tailscale"]))

    def test_proot_detection(self):
        detect = '{{ includeTemplate "is-proot" . }}'
        self.assertEqual(self.chezmoi(PROOT, "execute-template", stdin=detect).stdout, "true")
        self.assertEqual(self.chezmoi({}, "execute-template", stdin=detect).stdout, "")
        # 平板的 kernel 字串不一定帶 android:data 的 isProot 可以直接指定(也給測試用)
        self.assertEqual(self.chezmoi({}, "execute-template", data={"isProot": True}, stdin=detect).stdout, "true")
        self.assertEqual(self.chezmoi(PROOT, "execute-template", data={"isProot": False}, stdin=detect).stdout, "")
        # 原生 Termux 的 kernel 也是 Android 的,但它不是 proot
        android = {"chezmoi": {"os": "android", "kernel": {"osrelease": "5.15.123-android14-11-g0a1b2c3d4e5f"}}}
        self.assertEqual(self.chezmoi(android, "execute-template", stdin=detect).stdout, "")

    def test_mac_installs_tailscale_app_with_brew_cask(self):
        darwin = f"{SCRIPTS}/run_onchange_before_install-packages-darwin.sh.tmpl"
        brew = self.render(MAC, darwin, ["tailscale", "eza"])
        self.assert_sh(brew)
        self.assertIn('brew "eza"', brew.splitlines())
        self.assertNotIn('brew "tailscale', brew)
        self.assertIn("tailscale-app", brew)
        self.assertNotIn("tailscale-app", self.render(MAC, darwin, ["eza"]))
        # Linux 的 installer 不在 mac 跑,也不記略過
        self.assertEqual(self.render(MAC, f"{SCRIPTS}/run_onchange_after_install-tailscale.sh.tmpl", ["tailscale"]).strip(), "")
        self.assertNotIn("skip_env", self.render(MAC, f"{SCRIPTS}/{RECORDER}", ["tailscale"]))

    def test_mac_installs_chrome_with_brew_cask(self):
        # #348:macOS 的 headless-chrome 走 brew 的 google-chrome cask;Linux 的 .deb 腳本不在 mac 跑,也不記略過
        darwin = f"{SCRIPTS}/run_onchange_before_install-packages-darwin.sh.tmpl"
        brew = self.render(MAC, darwin, ["headless-chrome"])
        self.assert_sh(brew)
        self.assertIn('brew install --cask "google-chrome"', brew)
        self.assertNotIn("google-chrome", self.render(MAC, darwin, ["eza"]))
        self.assertEqual(self.render(MAC, f"{SCRIPTS}/run_onchange_after_install-headless-chrome.sh.tmpl",
                                     ["headless-chrome"]).strip(), "")
        self.assertNotIn("skip_env 'headless-chrome'", self.render(MAC, f"{SCRIPTS}/{RECORDER}", ["headless-chrome"]))

    def test_mac_chrome_already_in_applications_is_skipped(self):
        # #348:從官網裝過 Chrome 的 Mac,brew 裝 cask 失敗,比照 tailscale 印略過、apply 照樣跑完
        run, log = self.run_darwin_packages(["headless-chrome", "eza"], "google-chrome")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("--cask google-chrome", log)
        self.assertIn("略過 google-chrome", run.stdout)

    def run_darwin_packages(self, tools, failing_cask):
        """在 Linux 上跑 mac 的套件腳本:假的 brew 記下收到的參數,裝 failing_cask 時失敗(像 app 已經從官網裝過)。"""
        bindir = self.dir / "bin"
        bindir.mkdir(exist_ok=True)
        log = self.dir / "brew.log"
        fake = bindir / "brew"
        fake.write_text(f"""#!/bin/sh
echo "$*" >> {log}
fail() {{ echo "Error: It seems there is already an App at '/Applications/Tailscale.app'." >&2; exit 1; }}
if [ "$1" = bundle ]; then
  in=$(cat); echo "$in" >> {log}
  case "$in" in *'cask "{failing_cask}"'*) fail;; esac
fi
case "$*" in *"--cask {failing_cask}"*) fail;; esac
exit 0
""", encoding="utf-8")
        fake.chmod(0o755)
        script = self.dir / "darwin.sh"
        script.write_text(self.render(MAC, f"{SCRIPTS}/run_onchange_before_install-packages-darwin.sh.tmpl", tools),
                          encoding="utf-8")
        env = {"PATH": f"{bindir}:/usr/bin:/bin", "HOME": str(self.dir)}
        run = subprocess.run(["sh", str(script)], env=env, capture_output=True, text=True)
        return run, log.read_text(encoding="utf-8")

    def test_mac_cask_failure_is_skipped_and_apply_keeps_going(self):
        # spec #271 user story 5:Tailscale.app 已經從官網或 App Store 裝過,brew 裝 cask 失敗,apply 照樣跑完
        run, log = self.run_darwin_packages(["tailscale", "eza"], "tailscale-app")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('brew "eza"', log)
        self.assertIn("tailscale-app", log)
        self.assertIn("略過 tailscale-app", run.stdout)
        self.assertIn("/Applications", run.stdout)

    # ===============================================================
    # 裝不了的勾了:不裝、記進略過彙整,彙整分得出兩種原因
    # ===============================================================
    def assert_sh(self, text):
        path = self.dir / "s.sh"
        path.write_text(text, encoding="utf-8")
        subprocess.run(["sh", "-n", str(path)], check=True)

    def test_unsupported_tool_is_not_installed_but_recorded_with_reason(self):
        cases = (
            ("wsl", WSL, "headless-chrome", "run_onchange_after_install-headless-chrome.sh.tmpl",
             "WSL 不裝 Linux 的 Chrome，查原因到遠端主機做"),
            ("android", ANDROID, "playwright-cli", "run_onchange_after_npm-install-playwright-cli.sh.tmpl",
             "Playwright 只支援 Linux、macOS、Windows，原生 Termux 的 Node 一跑就報 Unsupported platform：android"),
            ("arm", ARM, "headless-chrome", "run_onchange_after_install-headless-chrome.sh.tmpl",
             "Google 只出 amd64 的 .deb"),
        )
        for name, env, tool, script, reason in cases:
            with self.subTest(env=name, tool=tool):
                self.assertEqual(self.render(env, f"{SCRIPTS}/{script}", [tool, "fzf"]).strip(), "")
                rec = self.render(env, f"{SCRIPTS}/{RECORDER}", [tool, "fzf"])
                self.assert_sh(rec)
                self.assertIn(f"skip_env '{tool}' '{reason}'", rec)
                self.assertNotIn("'fzf'", rec)
                summary = self.render(env, f"{SCRIPTS}/{SUMMARY}", [tool])
                self.assert_sh(summary)
                self.assertIn("== 這台裝不了,以下選裝工具已略過", summary)

    def test_installable_tool_is_installed_and_not_recorded(self):
        self.assertNotEqual(self.render({}, f"{SCRIPTS}/run_onchange_after_install-headless-chrome.sh.tmpl",
                                        ["headless-chrome"]).strip(), "")
        self.assertEqual(self.render({}, f"{SCRIPTS}/{RECORDER}", ["headless-chrome"]).strip(), "")
        # #349:headless-chrome 裝不了的這幾台,playwright-cli 照裝(attach 遠端瀏覽器)
        for name, env in (("wsl", WSL), ("arm", ARM), ("fedora", FEDORA), ("mac", MAC)):
            with self.subTest(env=name):
                self.assertNotEqual(self.render(env, f"{SCRIPTS}/run_onchange_after_npm-install-playwright-cli.sh.tmpl",
                                                ["playwright-cli"]).strip(), "")
                self.assertEqual(self.render(env, f"{SCRIPTS}/{RECORDER}", ["playwright-cli"]).strip(), "")

    def test_playwright_cli_without_local_chrome_points_to_attach(self):
        # #349:沒有本機 Chrome 不擋安裝(exit 0),提醒改用 attach 接遠端瀏覽器。macOS 照 Playwright 找 chrome
        # channel 的位置(/Applications/Google Chrome.app),跑測試的主機沒有那支,所以一定走到提醒。
        # playwright-cli 換成假的、放在 mise 的 shims(macOS 也由 mise 裝,#386):已經 ≥ 下限,install-browser 什麼都不做。
        # PATH 上另有一支低於下限的(#383 裝的 brew 那份):腳本要用 shims 那份
        shims = self.dir / ".local/share/mise/shims"
        old = self.dir / "homebrew/bin"
        for d, v in ((shims, "9.9.9"), (old, "0.0.1")):
            d.mkdir(parents=True)
            (d / "playwright-cli").write_text(f'#!/bin/sh\n[ "$1" = --version ] && echo {v}\nexit 0\n')
            (d / "playwright-cli").chmod(0o755)
        script = self.render(MAC, f"{SCRIPTS}/run_onchange_after_npm-install-playwright-cli.sh.tmpl", ["playwright-cli"])
        self.assertIn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", script)
        path = self.dir / "pw.sh"
        path.write_text(script, encoding="utf-8")
        run = subprocess.run(["sh", str(path)], capture_output=True, text=True,
                             env={"PATH": f"{old}:/usr/bin:/bin", "HOME": str(self.dir)})
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("低於", run.stderr)
        self.assertIn("playwright-cli attach --extension", run.stderr)
        self.assertIn("playwright-cli attach --cdp=", run.stderr)

    def test_summary_tells_no_root_from_unsupported(self):
        summary = self.render(WSL, f"{SCRIPTS}/{SUMMARY}", ["headless-chrome"])
        self.assertIn("env-skipped", summary)
        self.assertIn("root-skipped", summary)
        self.assertIn("== 沒有 root,以下步驟已略過", summary)

    def test_minimal_is_shell_experience_only(self):
        out = self.init({}, "minimal").stdout
        self.assertIn('    machineUse = "minimal"', out)
        self.assertIn(self.tools_line(LEAN), out)

    def test_cloudflared_is_in_full_not_lean_and_installed_by_mise_or_brew(self):
        labels = self.chezmoi({}, "execute-template", stdin='{{ includeTemplate "tool-menu-labels" . }}').stdout
        self.assertIn("cloudflared      Cloudflare Tunnel:把服務開給 tailnet 外的人 [mise]", labels.splitlines())
        self.assertIn('"cloudflared"', self.init({}, "full").stdout)
        self.assertNotIn('"cloudflared"', self.init({}, "minimal").stdout)
        mise = self.render({}, "home/dot_config/mise/conf.d/dotfiles.toml.tmpl", ["cloudflared"])
        self.assertIn('"cloudflared" = "latest"', mise.splitlines())
        brew = self.render(MAC, f"{SCRIPTS}/run_onchange_before_install-packages-darwin.sh.tmpl", ["cloudflared"])
        self.assertIn('brew "cloudflared"', brew.splitlines())

    def test_mac_minimal_is_the_same_lean(self):
        out = self.init(MAC, "minimal").stdout
        self.assertIn('    machineUse = "minimal"', out)
        self.assertIn(self.tools_line(LEAN), out)

    # ===============================================================
    # 原生 Termux(#274):跟 Linux、macOS 同一套用途與選單,pkg 有的工具都能勾
    # ===============================================================
    def write_config(self, use, tools):
        (self.dir / "none.toml").write_text(
            f'[data]\n    machineUse = "{use}"\n    tools = {json.dumps(tools)}\n    toolsSchema = 3\n'
            '    gitUserName = "e2e"\n    gitUserEmail = "e2e@example.com"\n', encoding="utf-8")

    def labels(self, env):
        return self.chezmoi(env, "execute-template", stdin='{{ includeTemplate "tool-menu-labels" . }}').stdout.splitlines()

    def test_android_asks_use_and_menu(self):
        gh = next(l for l in self.labels(ANDROID) if l.startswith("gh "))
        out = self.init(ANDROID, "custom", [gh]).stdout
        self.assertIn('    machineUse = "custom"', out)
        self.assertIn(self.tools_line(["gh"]), out)

    def test_android_minimal_is_ubuntu_minimal(self):
        # 精簡只放 shell 體驗(#273),每一項 Termux 都裝得了:Termux 的精簡跟 Ubuntu 的一樣
        out = self.init(ANDROID, "minimal").stdout
        self.assertIn('    machineUse = "minimal"', out)
        self.assertIn(self.tools_line(LEAN), out)

    def test_android_keeps_hand_added_tool_after_init(self):
        # 以前 android 每次 init 都把 tools 重算回固定那幾項,edit-config 手動加的會不見
        self.write_config("custom", ["gh", "ttyd"])
        template = (self.source / CONFIG_TEMPLATE).read_text(encoding="utf-8")
        out = self.chezmoi(ANDROID, "execute-template", "--init", stdin=template).stdout
        self.assertIn(self.tools_line(["gh", "ttyd"]), out)

    def test_android_unsupported_tools_not_installed_but_recorded(self):
        scripts = {
            "tailscale": "run_onchange_after_install-tailscale.sh.tmpl",
            "code-server": "run_onchange_after_install-official.sh.tmpl",
            "claude": "run_onchange_after_install-official.sh.tmpl",
            "opencode": "run_onchange_after_install-official.sh.tmpl",
            "herdr": "run_onchange_after_install-official.sh.tmpl",
            "agent-config": "run_onchange_after_install-agent-config.sh.tmpl",
            "headless-chrome": "run_onchange_after_install-headless-chrome.sh.tmpl",
            "playwright-cli": "run_onchange_after_npm-install-playwright-cli.sh.tmpl",
        }
        for tool, script in scripts.items():
            with self.subTest(tool=tool):
                self.assertEqual(self.render(ANDROID, f"{SCRIPTS}/{script}", [tool]).strip(), "")
        rec = self.render(ANDROID, f"{SCRIPTS}/{RECORDER}", [*scripts, "btop", "gh", "wakatime"])
        self.assert_sh(rec)
        recorded = sorted(l.split("'")[1] for l in rec.splitlines() if l.startswith("skip_env "))
        self.assertEqual(recorded, sorted([*scripts, "btop"]))
        self.assertIn("Android app", next(l for l in rec.splitlines() if l.startswith("skip_env 'tailscale'")))
        summary = self.render(ANDROID, f"{SCRIPTS}/{SUMMARY}", ["claude"])
        self.assert_sh(summary)
        self.assertIn("== 這台裝不了,以下選裝工具已略過", summary)

    def test_android_annotations(self):
        got = {l.split(" ")[0] for l in self.labels(ANDROID) if "（裝不了：" in l}
        self.assertEqual(got, {"tailscale", "btop", "code-server", "headless-chrome", "playwright-cli",
                               "claude", "opencode", "pi", "herdr", "agent-config", "codegraph", "snapserver",
                               "earlyoom", "bottom", "windows-mcp", "openssh-server"})

    def test_android_codex_is_pkg(self):
        # #348:Termux 的 codex 走 termux-packages 的 codex,不跑官方 installer;設定目錄 ~/.codex 跟著部署
        pkgs = self.render(ANDROID, f"{SCRIPTS}/run_onchange_before_install-packages.sh.tmpl", ["codex"])
        line = next(l for l in pkgs.splitlines() if l.startswith("for pkg in"))
        self.assertIn("codex", line.replace(";", " ").split())
        self.assertEqual(self.render(ANDROID, f"{SCRIPTS}/run_onchange_after_install-official.sh.tmpl", ["codex"]).strip(), "")
        self.assertNotIn("skip_env 'codex'", self.render(ANDROID, f"{SCRIPTS}/{RECORDER}", ["codex"]))
        ignore = self.render(ANDROID, "home/.chezmoiignore", ["codex"])
        self.assertNotIn(".codex", [l.strip() for l in ignore.splitlines()])

    def test_android_installs_pkg_tools(self):
        tools = ["fastfetch", "gh", "ffmpeg", "ttyd", "cloudflared", "zsh"]
        pkgs = self.render(ANDROID, f"{SCRIPTS}/run_onchange_before_install-packages.sh.tmpl", tools)
        line = next(l for l in pkgs.splitlines() if l.startswith("for pkg in"))
        for p in tools:
            self.assertIn(p, line.replace(";", " ").split())
        self.assertNotIn("nodejs-lts", pkgs)

    def test_android_node_is_pkg_nodejs_lts_not_nvm(self):
        for tool in ("node", "wakatime"):
            with self.subTest(tool=tool):
                pkgs = self.render(ANDROID, f"{SCRIPTS}/run_onchange_before_install-packages.sh.tmpl", [tool])
                self.assertIn("nodejs-lts", pkgs)
                self.assert_sh(pkgs)
                self.assertNotIn("libatomic1", pkgs)
        # wakatime 在 Termux 實測裝得起來(linux 版 wakatime-cli 能跑、連得到 API),不標裝不了
        self.assertNotEqual(self.render(ANDROID, f"{SCRIPTS}/run_onchange_after_install-wakatime.sh.tmpl", ["wakatime"]).strip(), "")

    def test_android_gets_tools_command(self):
        out = self.render(ANDROID, "home/dot_local/bin/executable_tools.tmpl", [])
        first = out.splitlines()[0]
        self.assertTrue(first.startswith("#!") and first != "#!/bin/sh", first)
        self.assertIn("chezmoi init --prompt", out)

    def test_android_does_not_deploy_config_of_unsupported_clients(self):
        # codex 在 Termux 走 pkg(#348),~/.codex 照部署,由 test_android_codex_is_pkg 驗
        ignore = self.render(ANDROID, "home/.chezmoiignore", ["claude", "opencode", "agent-config", "code-server"])
        lines = {l.strip() for l in ignore.splitlines()}
        for target in (".claude", ".config/opencode", ".config/skillshare", ".config/code-server"):
            self.assertIn(target, lines)

    # ===============================================================
    # snapserver(#290):已配置主機上自己開關的朗讀串流服務
    # ===============================================================
    def test_snapserver_menu_states_per_environment(self):
        # 靠 systemd user service 開關、apt 裝:沒有 systemd 或 apt 的環境裝不了,WSL 抓不到自己的 tailnet IP 不建議
        expected = {
            "ubuntu": ({}, None),
            "arm": (ARM, None),
            "wsl": (WSL, "不建議"),
            "proot": (PROOT, "裝不了"),
            "fedora": (FEDORA, "裝不了"),
            "mac": (MAC, "裝不了"),
            "android": (ANDROID, "裝不了"),
            "windows": ({"chezmoi": {"os": "windows"}}, "裝不了"),
        }
        for name, (env, mark) in expected.items():
            with self.subTest(env=name):
                line = next(l for l in self.labels(env) if l.startswith("snapserver "))
                self.assertIn("會一併裝 ffmpeg、uv)", line)
                if mark is None:
                    self.assertNotIn("（", line.split("ffmpeg", 1)[1])
                else:
                    self.assertIn(f"（{mark}：", line)
        windows = next(l for l in self.labels({"chezmoi": {"os": "windows"}}) if l.startswith("snapserver "))
        self.assertIn("沒有 Windows 版", windows)

    def test_snapserver_installs_snapserver_and_ffmpeg_with_apt(self):
        pkgs = self.render({}, f"{SCRIPTS}/run_onchange_before_install-packages.sh.tmpl", ["snapserver"])
        self.assert_sh(pkgs)
        line = next(l for l in pkgs.splitlines() if l.startswith("for pkg in"))
        words = line.replace(";", " ").split()
        self.assertIn("snapserver", words)
        self.assertIn("ffmpeg", words)

    def fake_tailscale(self, script):
        """PATH 最前面放一支假的 tailscale(樣板在 apply 時跑 tailscale ip -4 取 tailnet IP)。"""
        bindir = self.dir / "fakebin"
        bindir.mkdir(exist_ok=True)
        fake = bindir / "tailscale"
        fake.write_text("#!/bin/sh\n" + script + "\n", encoding="utf-8")
        fake.chmod(0o755)
        return str(bindir)

    def snapserver_conf(self, tailscale_script):
        template = (ROOT / "home/dot_config/snapserver/snapserver.conf.tmpl").read_text(encoding="utf-8")
        return self.chezmoi({}, "execute-template", data={"tools": ["snapserver"]}, stdin=template,
                            path_prepend=self.fake_tailscale(tailscale_script)).stdout

    def binds(self, conf):
        return [l.split("=", 1)[1].strip() for l in conf.splitlines() if l.startswith("bind_to_address")]

    def test_snapserver_binds_every_port_to_tailnet_ip(self):
        conf = self.snapserver_conf('[ "$1 $2" = "ip -4" ] && echo 100.64.0.7')
        # 串流、控制、網頁三個 port;新舊版的段名各寫一次(Ubuntu 24.04 是 0.27、26.04 是 0.34)
        self.assertTrue(self.binds(conf))
        self.assertEqual(set(self.binds(conf)), {"100.64.0.7"})
        for section in ("[http]", "[tcp]", "[tcp-control]", "[stream]", "[tcp-streaming]"):
            self.assertIn(section, conf.splitlines())
        settings = "\n".join(l for l in conf.splitlines() if not l.startswith("#"))
        self.assertNotIn("0.0.0.0", settings)
        self.assertNotIn("= ::", settings)
        source = next(l for l in conf.splitlines() if l.startswith("source"))
        self.assertIn("pipe://" + str(Path.home() / ".local/state/voice-out/snapfifo"), source)
        self.assertIn("sampleformat=48000:16:2", source)
        self.assertIn("mode=create", source)

    def test_snapserver_falls_back_to_loopback_without_tailnet_ip(self):
        # tailscale 沒登入(或還沒裝):只綁 127.0.0.1,不會變成所有網卡
        conf = self.snapserver_conf("echo 'Tailscale is stopped.' >&2; exit 1")
        self.assertEqual(set(self.binds(conf)), {"127.0.0.1"})

    def test_snapserver_files_deployed_only_when_installing(self):
        targets = {".config/snapserver", ".config/systemd/user/voice-out.service", ".local/bin/voice-out",
                   ".local/bin/voice-out-speak"}
        for name, env, tools, ignored in (("ubuntu ticked", {}, ["snapserver"], False),
                                          ("ubuntu unticked", {}, ["ffmpeg"], True),
                                          ("android ticked", ANDROID, ["snapserver"], True)):
            with self.subTest(case=name):
                lines = {l.strip() for l in self.render(env, "home/.chezmoiignore", tools).splitlines()}
                if ignored:
                    self.assertLessEqual(targets, lines)
                else:
                    self.assertFalse(targets & lines)

    def test_snapserver_disables_packaged_system_service(self):
        # 套件自帶的系統服務監聽所有網卡、開機自動啟動:停用並關掉,改由 voice-out 開關 user service
        script = f"{SCRIPTS}/run_onchange_after_install-snapserver.sh.tmpl"
        self.assertEqual(self.render(ANDROID, script, ["snapserver"]).strip(), "")
        self.assertEqual(self.render({}, script, ["ffmpeg"]).strip(), "")
        text = self.render({}, script, ["snapserver"])
        self.assert_sh(text)
        bindir = self.dir / "bin"
        bindir.mkdir()
        log = self.dir / "calls.log"
        for name, body in (("sudo", '"$@"'), ("systemctl", "exit 0"), ("snapserver", "exit 0"),
                           ("deb-systemd-helper", "exit 0")):
            (bindir / name).write_text(f'#!/bin/sh\necho "{name} $*" >> {log}\n{body}\n', encoding="utf-8")
            (bindir / name).chmod(0o755)
        path = self.dir / "s.sh"
        path.write_text(text, encoding="utf-8")
        run = subprocess.run(["sh", str(path)], env={"PATH": f"{bindir}:/usr/bin:/bin", "HOME": str(self.dir)},
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        calls = log.read_text(encoding="utf-8").splitlines()
        self.assertIn("systemctl disable snapserver.service", calls)
        self.assertFalse([c for c in calls if "enable " in c and "disable" not in c])

    # ===============================================================
    # snapclient(#292):個人電腦用 CLI 收聽朗讀串流
    # ===============================================================
    def test_snapclient_menu_states_per_environment(self):
        # apt、Termux 的 pkg、brew 都有;Windows 由 mise 裝官方 zip(#326);非 Debian 系沒有 apt;proot 沒有音效裝置
        expected = {
            "ubuntu": ({}, None),
            "arm": (ARM, None),
            "wsl": (WSL, None),
            "mac": (MAC, None),
            "android": (ANDROID, None),
            "proot": (PROOT, "不建議"),
            "fedora": (FEDORA, "裝不了"),
            "windows": ({"chezmoi": {"os": "windows"}}, None),
        }
        for name, (env, mark) in expected.items():
            with self.subTest(env=name):
                line = next(l for l in self.labels(env) if l.startswith("snapclient "))
                if mark is None:
                    self.assertNotIn("（不建議：", line)
                    self.assertNotIn("（裝不了：", line)
                else:
                    self.assertIn(f"（{mark}：", line)

    def test_snapclient_package_per_platform(self):
        # apt 的 snapclient、Termux 的 snapcast-client(主 repo 的 subpackage,靠 pulseaudio)、brew 的 snapcast
        for name, env, path, pkg in (
                ("ubuntu", {}, "run_onchange_before_install-packages.sh.tmpl", "snapclient"),
                ("android", ANDROID, "run_onchange_before_install-packages.sh.tmpl", "snapcast-client"),
                ("mac", MAC, "run_onchange_before_install-packages-darwin.sh.tmpl", "snapcast")):
            with self.subTest(env=name):
                ticked = self.render(env, f"{SCRIPTS}/{path}", ["snapclient"])
                self.assert_sh(ticked)
                self.assertRegex(ticked, rf"(?<![\w-]){pkg}(?![\w-])")
                self.assertNotRegex(self.render(env, f"{SCRIPTS}/{path}", ["vim"]), rf"(?<![\w-]){pkg}(?![\w-])")

    def test_snapclient_disables_packaged_system_service(self):
        # apt 的 snapclient 自帶開機自動啟動的系統服務(_snapclient 帳號、靠 mDNS 找伺服器):停用並關掉,
        # 要聽時自己跑或用 user service(voice-out 的情境文件)
        script = f"{SCRIPTS}/run_onchange_after_install-snapclient.sh.tmpl"
        for name, env, tools in (("android", ANDROID, ["snapclient"]), ("mac", MAC, ["snapclient"]),
                                 ("unticked", {}, ["snapserver"])):
            with self.subTest(case=name):
                self.assertEqual(self.render(env, script, tools).strip(), "")
        text = self.render({}, script, ["snapclient"])
        self.assert_sh(text)
        bindir = self.dir / "bin"
        bindir.mkdir()
        log = self.dir / "calls.log"
        for name, body in (("sudo", '"$@"'), ("systemctl", "exit 0"), ("snapclient", "exit 0"),
                           ("deb-systemd-helper", "exit 0")):
            (bindir / name).write_text(f'#!/bin/sh\necho "{name} $*" >> {log}\n{body}\n', encoding="utf-8")
            (bindir / name).chmod(0o755)
        path = self.dir / "s.sh"
        path.write_text(text, encoding="utf-8")
        run = subprocess.run(["sh", str(path)], env={"PATH": f"{bindir}:/usr/bin:/bin", "HOME": str(self.dir)},
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        calls = log.read_text(encoding="utf-8").splitlines()
        self.assertIn("systemctl disable snapclient.service", calls)
        self.assertFalse([c for c in calls if "enable " in c and "disable" not in c])


    # ===============================================================
    # earlyoom(#298):保護保留服務與常駐服務,記憶體快滿先砍最肥的程序
    # ===============================================================
    def test_earlyoom_menu_states_and_presets(self):
        # 只有 systemd 跑著、走 apt 的 Linux 裝得了;full 預設勾、minimal 不勾
        for name, env, mark in (("ubuntu", {}, None), ("arm", ARM, None), ("wsl", WSL, "裝不了"),
                                ("proot", PROOT, "裝不了"), ("fedora", FEDORA, "裝不了"), ("mac", MAC, "裝不了"),
                                ("android", ANDROID, "裝不了"), ("windows", {"chezmoi": {"os": "windows"}}, "裝不了")):
            with self.subTest(env=name):
                line = next(l for l in self.labels(env) if l.startswith("earlyoom "))
                if mark is None:
                    self.assertNotIn("（不建議：", line)
                    self.assertNotIn("（裝不了：", line)
                else:
                    self.assertIn(f"（{mark}：", line)
        self.assertIn('"earlyoom"', self.init({}, "full").stdout)
        self.assertNotIn('"earlyoom"', self.init({}, "minimal").stdout)

    def test_earlyoom_package_is_apt(self):
        pkgs = self.render({}, f"{SCRIPTS}/run_onchange_before_install-packages.sh.tmpl", ["earlyoom"])
        self.assertRegex(pkgs, r"(?<![\w-])earlyoom(?![\w-])")
        self.assertNotRegex(self.render({}, f"{SCRIPTS}/run_onchange_before_install-packages.sh.tmpl", ["vim"]),
                            r"(?<![\w-])earlyoom(?![\w-])")

    def run_setup(self, tool, env=None, data=None, phase="after"):
        """跑渲染出來的 install-<tool>:sudo、systemctl 是假的,寫 /etc 的改寫到 self.dir/root 底下。"""
        script = f"{SCRIPTS}/run_onchange_{phase}_install-{tool}.sh.tmpl"
        text = self.chezmoi(env or {}, "execute-template", data={"tools": [tool], **(data or {})},
                            stdin=(self.source / script).read_text(encoding="utf-8")).stdout
        self.assert_sh(text)
        root = self.dir / "root"
        (root / "etc/default").mkdir(parents=True, exist_ok=True)  # 真機一定有,套件自帶的 earlyoom 也寫這裡
        bindir = self.dir / "bin"
        bindir.mkdir(exist_ok=True)
        log = self.dir / "calls.log"
        # 假 sudo:記下指令;tee、mkdir 的絕對路徑改到 root 底下,其他照跑
        (bindir / "sudo").write_text(f"""#!/bin/sh
echo "sudo $*" >> {log}
cmd=$1; shift
case "$cmd" in
  tee|mkdir|rm)
    out=""
    for a; do case "$a" in /*) out="$out {root}$a";; *) out="$out $a";; esac; done
    exec "$cmd" $out;;
esac
exec "$cmd" "$@"
""", encoding="utf-8")
        (bindir / "systemctl").write_text(f'#!/bin/sh\necho "systemctl $*" >> {log}\n', encoding="utf-8")
        (bindir / "earlyoom").write_text("#!/bin/sh\n", encoding="utf-8")
        for f in ("sudo", "systemctl", "earlyoom"):
            (bindir / f).chmod(0o755)
        path = self.dir / "s.sh"
        path.write_text(text, encoding="utf-8")
        run = subprocess.run(["sh", str(path)], env={"PATH": f"{bindir}:/usr/bin:/bin", "HOME": str(self.dir)},
                             capture_output=True, text=True)
        calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        return run, root, calls

    def test_earlyoom_script_empty_when_unticked_or_unsupported(self):
        script = f"{SCRIPTS}/run_onchange_after_install-earlyoom.sh.tmpl"
        self.assertEqual(self.render({}, script, ["vim"]).strip(), "")
        for name, env in (("wsl", WSL), ("fedora", FEDORA), ("mac", MAC), ("android", ANDROID)):
            with self.subTest(env=name):
                self.assertEqual(self.render(env, script, ["earlyoom"]).strip(), "")

    def test_earlyoom_protects_reserved_and_resident_services(self):
        run, root, _ = self.run_setup("earlyoom")
        self.assertEqual(run.returncode, 0, run.stderr)
        etc = root / "etc/systemd/system"
        # 常駐服務:system.slice 整層;保留服務的保底量也要掛在 system.slice 才拿得到
        slice_conf = (etc / "system.slice.d/50-earlyoom.conf").read_text(encoding="utf-8").splitlines()
        for line in ("[Slice]", "MemoryMin=512M", "MemoryLow=15%", "CPUWeight=1000"):
            self.assertIn(line, slice_conf)
        # 保留服務:每個 unit 各一份 drop-in;tailscaled 用前綴 drop-in,tailscaled-preview 也套到
        for unit in ("ssh.service", "tailscaled.service", "tailscaled-.service",
                     "snap.amazon-ssm-agent.amazon-ssm-agent.service", "systemd-journald.service", "dbus.service"):
            with self.subTest(unit=unit):
                conf = (etc / f"{unit}.d/50-earlyoom.conf").read_text(encoding="utf-8").splitlines()
                for line in ("[Service]", "MemoryMin=infinity", "CPUWeight=1000"):
                    self.assertIn(line, conf)

    def test_earlyoom_config_thresholds_and_avoid_list(self):
        run, root, _ = self.run_setup("earlyoom")
        self.assertEqual(run.returncode, 0, run.stderr)
        text = (root / "etc/default/earlyoom").read_text(encoding="utf-8")
        line = next(l for l in text.splitlines() if l.startswith("EARLYOOM_ARGS="))
        # systemd 的 $EARLYOOM_ARGS 照空白切、不去引號:值裡不能有引號
        self.assertNotIn("'", line)
        args = line.split("=", 1)[1].strip('"').split()
        self.assertEqual(args[args.index("-m") + 1], "5")
        self.assertEqual(args[args.index("-s") + 1], "10")
        avoid = re.compile(args[args.index("--avoid") + 1])
        # /proc/<pid>/comm 截到 15 字元(實測 ssm-agent 是 amazon-ssm-agen、ssm-agent-worke)
        for comm in ("sshd", "sshd-session", "tailscaled", "amazon-ssm-agen", "ssm-agent-worke", "systemd",
                     "systemd-journal", "dbus-daemon", "dockerd", "containerd", "herdr"):
            self.assertTrue(avoid.search(comm), comm)
        for comm in ("node", "MainThread", "2.1.322", "codex", "tsc", "mysqld"):
            self.assertFalse(avoid.search(comm), comm)

    def test_earlyoom_applies_without_restarting_services(self):
        run, _, calls = self.run_setup("earlyoom")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("systemctl daemon-reload", calls)
        self.assertIn("systemctl enable earlyoom.service", calls)
        self.assertIn("systemctl restart earlyoom.service", calls)
        restarted = [c for c in calls if re.search(r"\b(restart|stop|reload-or-restart|try-restart)\b", c)
                     and "earlyoom" not in c]
        self.assertEqual(restarted, [])

    # ===============================================================
    # openssh-server(#398):WSL 改聽 127.0.0.1:2222,避開 Windows sshd 的 22
    # ===============================================================
    OPENSSH = f"{SCRIPTS}/run_onchange_before_install-openssh-server.sh.tmpl"

    def fake_openssh_installed(self, installed):
        """假 dpkg-query:openssh-server 裝了沒(run_setup 的 PATH 先找 self.dir/bin)。"""
        bindir = self.dir / "bin"
        bindir.mkdir(exist_ok=True)
        status = "install ok installed" if installed else ""
        (bindir / "dpkg-query").write_text(f"#!/bin/sh\nprintf '{status}'\n", encoding="utf-8")
        (bindir / "dpkg-query").chmod(0o755)

    def openssh_conf(self, root):
        conf = (root / "etc/ssh/sshd_config.d/50-wsl-port.conf").read_text(encoding="utf-8").splitlines()
        return [l for l in conf if not l.startswith("#")]

    def test_openssh_server_setup_only_on_wsl(self):
        self.assertEqual(self.render(WSL, self.OPENSSH, ["vim"]).strip(), "")
        for name, env in (("ubuntu", {}), ("fedora", FEDORA), ("mac", MAC), ("android", ANDROID)):
            with self.subTest(env=name):
                self.assertEqual(self.render(env, self.OPENSSH, ["openssh-server"]).strip(), "")

    def test_openssh_server_config_runs_before_package_install(self):
        # apt 裝 openssh-server 時 postinst 立刻啟動 sshd:設定片段要先寫好,不然在 22 跟 Windows 的 sshd 撞號。
        # chezmoi 照 target 名字母序跑同一階段的腳本(去掉 run_、onchange_、before_ 前綴)
        scripts = sorted(p.name for p in (self.source / SCRIPTS).glob("run_*install-*.sh.tmpl"))
        self.assertIn("run_onchange_before_install-openssh-server.sh.tmpl", scripts)
        self.assertNotIn("run_onchange_after_install-openssh-server.sh.tmpl", scripts)
        self.assertLess("install-openssh-server.sh", "install-packages.sh")

    def test_openssh_server_wsl_writes_config_before_package_exists(self):
        # 套件還沒裝:/etc/ssh/sshd_config.d 還不存在,照樣寫好;不重啟(postinst 第一次啟動就讀這份)
        self.fake_openssh_installed(False)
        for _ in range(2):   # 重跑:不重複寫、不報錯
            run, root, calls = self.run_setup("openssh-server", env=WSL, phase="before")
            self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.openssh_conf(root), ["Port 2222", "ListenAddress 127.0.0.1"])
        self.assertEqual([c for c in calls if c.startswith("systemctl")], [])

    def test_openssh_server_wsl_restarts_socket_when_installed(self):
        self.fake_openssh_installed(True)
        for _ in range(2):
            run, root, calls = self.run_setup("openssh-server", env=WSL, phase="before")
            self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.openssh_conf(root), ["Port 2222", "ListenAddress 127.0.0.1"])
        # socket activation:generator 在 daemon-reload 時讀 sshd_config,之後重啟 ssh.socket 才換 port
        self.assertLess(calls.index("systemctl daemon-reload"), calls.index("systemctl restart ssh.socket"))

    def test_openssh_server_wsl_port_comes_from_chezmoidata(self):
        # sshd 聽的 port 和連過去的 Host *-wsl 讀同一個值,改一處兩邊跟著變
        self.fake_openssh_installed(False)
        data = {"opensshServer": {"wslPort": 2022}}
        run, root, _ = self.run_setup("openssh-server", env=WSL, data=data, phase="before")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.openssh_conf(root), ["Port 2022", "ListenAddress 127.0.0.1"])
        ssh = self.chezmoi({}, "execute-template", data=data,
                           stdin=(self.source / "home/private_dot_ssh/private_config.tmpl").read_text(encoding="utf-8")).stdout
        block = ssh.split("Host *-wsl\n", 1)[1].split("\n\n", 1)[0].splitlines()
        self.assertIn("    Port 2022", block)
        self.assertIn("    HostName 127.0.0.1", block)

    # ===============================================================
    # authorized_keys(#459):repo 的公鑰清單 + 那台的 authorized_keys.local,其他行拿掉
    # ===============================================================
    # 清單裡應該有的(#454 留言的三台,獨立的期望值)
    LISTED = ["company-ec2", "desktop", "laptop"]

    def age_env(self, env, with_key=True):
        """env 加上「config 的 age.identity 指向一個存在的臨時 key 檔」(#502);with_key=False 是 identity 有設、檔案不在。"""
        key = self.dir / "age-identity.txt"
        if with_key and not key.exists():
            key.write_text(subprocess.run(["chezmoi", "age-keygen"], capture_output=True, text=True, check=True).stdout)
        return merge(env, {"chezmoi": {"config": {"age": {"identity": str(key)}}}})

    def apply_auth_keys(self, env=None, data=None):
        """只 apply ~/.ssh/authorized_keys 到暫存家目錄(self.dir/home)。回傳 (run, 部署出來的行)。"""
        home = self.dir / "home"
        home.mkdir(exist_ok=True)
        run = self.chezmoi(self.age_env(env or WSL), "--destination", str(home), "apply", "--force", "--recursive=false",
                           str(home / ".ssh"), str(home / ".ssh/authorized_keys"),
                           data={"tools": ["openssh-server"], "chezmoi": {"homeDir": str(home)}, **(data or {})},
                           check=False)
        auth = home / ".ssh/authorized_keys"
        return run, auth.read_text(encoding="utf-8").splitlines() if auth.exists() else None

    def test_authorized_keys_only_with_age_key_and_openssh_server_or_native_termux(self):
        for name, env, tools, ignored in (
                ("wsl", WSL, ["openssh-server"], False), ("ubuntu", {}, ["openssh-server"], False),
                ("android", ANDROID, [], False), ("android-vim", ANDROID, ["vim"], False),
                ("wsl unticked", WSL, ["vim"], True), ("ubuntu unticked", {}, [], True),
                ("fedora", FEDORA, ["openssh-server"], True), ("mac", MAC, ["openssh-server"], True),
                ("proot", PROOT, ["openssh-server"], True),
                ("windows", {"chezmoi": {"os": "windows", "kernel": {"osrelease": ""}}}, ["openssh-server"], True)):
            with self.subTest(env=name):
                lines = {l.strip() for l in self.render(self.age_env(env), "home/.chezmoiignore", tools).splitlines()}
                # Windows 是白名單:沒有 ! 放行就是排除
                listed = ".ssh/authorized_keys" in lines or ("*/*" in lines and "!.ssh/authorized_keys" not in lines)
                self.assertEqual(listed, ignored)

    def test_authorized_keys_not_managed_without_age_key(self):
        # #502:沒有 age key(identity 沒設,或設了但檔案不在)的機器不管 authorized_keys,Linux、原生 Termux 都一樣
        for name, env, tools in (("ubuntu", {}, ["openssh-server"]), ("wsl", WSL, ["openssh-server"]),
                                 ("android", ANDROID, [])):
            for case, e in (("no identity", env), ("identity file missing", self.age_env(env, with_key=False))):
                with self.subTest(env=name, case=case):
                    lines = {l.strip() for l in self.render(e, "home/.chezmoiignore", tools).splitlines()}
                    self.assertIn(".ssh/authorized_keys", lines)

    def test_authorized_keys_is_list_plus_local_and_drops_other_lines(self):
        ssh = self.dir / "home/.ssh"
        ssh.mkdir(parents=True, mode=0o755)
        local = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmm shared-old"
        (ssh / "authorized_keys").write_text("ssh-rsa AAAAB3stale github-company-key\n", encoding="utf-8")
        (ssh / "authorized_keys").chmod(0o644)
        (ssh / "authorized_keys.local").write_text(local, encoding="utf-8")   # 最後一行沒換行也要接得上
        run, lines = self.apply_auth_keys()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual([l.split()[-1] for l in lines], [*self.LISTED, "shared-old"])
        self.assertEqual(lines[-1], local)
        self.assertNotIn("github-company-key", "\n".join(lines))
        self.assertEqual((ssh / "authorized_keys").stat().st_mode & 0o777, 0o600)
        self.assertEqual(ssh.stat().st_mode & 0o777, 0o700)

    def test_authorized_keys_without_local_is_just_the_list(self):
        run, lines = self.apply_auth_keys()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual([l.split()[-1] for l in lines], self.LISTED)
        for line in lines:
            self.assertRegex(line, r"^ssh-ed25519 AAAA[A-Za-z0-9+/]+=* \S+$")

    def test_authorized_keys_line_removed_from_list_disappears(self):
        run, lines = self.apply_auth_keys()
        self.assertEqual(run.returncode, 0, run.stderr)
        run, after = self.apply_auth_keys(data={"authorizedKeys": lines[1:]})
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(after, lines[1:])

    def test_authorized_keys_empty_or_garbage_list_fails_and_keeps_file(self):
        ssh = self.dir / "home/.ssh"
        ssh.mkdir(parents=True)
        (ssh / "authorized_keys").write_text("existing\n", encoding="utf-8")
        for name, keys in (("空清單", []), ("混一行不是公鑰", ["<html>Not Found</html>"])):
            with self.subTest(case=name):
                run, lines = self.apply_auth_keys(data={"authorizedKeys": keys})
                self.assertNotEqual(run.returncode, 0)
                self.assertEqual(lines, ["existing"])

    def test_github_user_comes_from_chezmoidata(self):
        # 帳號只放 .chezmoidata 一處:agent-config 的 remote(sh、ps1)跟著換
        data = {"githubUser": "someone"}
        for script, env in (("run_onchange_after_install-agent-config.sh.tmpl", {}),
                            ("run_onchange_after_install-agent-config.ps1.tmpl",
                             {"chezmoi": {"os": "windows", "kernel": {"osrelease": ""}}})):
            with self.subTest(script=script):
                text = self.chezmoi(env, "execute-template", data={"tools": ["agent-config"], **data},
                                    stdin=(self.source / SCRIPTS / script).read_text(encoding="utf-8")).stdout
                self.assertIn("https://github.com/someone/agent-config.git", text)
                self.assertNotIn("henry5720", text)

    def test_earlyoom_numbers_come_from_chezmoidata(self):
        # 改 .chezmoidata 的 yaml,渲染出來的腳本跟著變(run_onchange 下次 apply 重跑)
        data = {"earlyoom": {"reservedUnits": ["ssh.service"], "reservedMemoryMin": "256M", "cpuWeight": 500,
                             "residentMemoryLow": "20%", "args": "-m 3 -s 5 --avoid ^(sshd)$"}}
        run, root, _ = self.run_setup("earlyoom", data=data)
        self.assertEqual(run.returncode, 0, run.stderr)
        etc = root / "etc/systemd/system"
        slice_conf = (etc / "system.slice.d/50-earlyoom.conf").read_text(encoding="utf-8")
        self.assertIn("MemoryMin=256M", slice_conf)
        self.assertIn("MemoryLow=20%", slice_conf)
        self.assertIn("CPUWeight=500", (etc / "ssh.service.d/50-earlyoom.conf").read_text(encoding="utf-8"))
        self.assertFalse((etc / "dbus.service.d").exists())
        self.assertIn("-m 3 -s 5", (root / "etc/default/earlyoom").read_text(encoding="utf-8"))

    # ===============================================================
    # bottom(#325):跨 OS 的資源監控,Linux 與 Windows 用 mise、macOS 用 brew;termux-packages 沒有
    # ===============================================================
    def test_bottom_menu_states_and_presets(self):
        for name, env, mark in (("ubuntu", {}, None), ("arm", ARM, None), ("wsl", WSL, None), ("proot", PROOT, None),
                                ("fedora", FEDORA, None), ("mac", MAC, None), ("android", ANDROID, "裝不了"),
                                ("windows", {"chezmoi": {"os": "windows", "kernel": {"osrelease": ""}}}, None)):
            with self.subTest(env=name):
                line = next(l for l in self.labels(env) if l.startswith("bottom "))
                self.assertIn("btm", line)
                if mark is None:
                    self.assertNotIn("（不建議：", line)
                    self.assertNotIn("（裝不了：", line)
                else:
                    self.assertIn(f"（{mark}：", line)
        self.assertIn('"bottom"', self.init({}, "full").stdout)
        self.assertNotIn('"bottom"', self.init({}, "minimal").stdout)

    # ===============================================================
    # opencode(#318):Linux、macOS 官方 installer,Windows 走 mise 的 npm backend,原生 Termux 裝不了
    # ===============================================================
    def test_opencode_menu_states_per_environment(self):
        for name, env, mark in (("ubuntu", {}, None), ("mac", MAC, None), ("android", ANDROID, "裝不了"),
                                ("windows", {"chezmoi": {"os": "windows", "kernel": {"osrelease": ""}}}, None)):
            with self.subTest(env=name):
                line = next(l for l in self.labels(env) if l.startswith("opencode "))
                if mark is None:
                    self.assertNotIn("（不建議：", line)
                    self.assertNotIn("（裝不了：", line)
                else:
                    self.assertIn(f"（{mark}：", line)

    # ===============================================================
    # codegraph(#323):Linux、macOS 用 npm 全域套件,Windows 用 mise(aqua),原生 Termux 裝不了
    # ===============================================================
    def test_codegraph_menu_states_per_environment(self):
        for name, env, mark in (("ubuntu", {}, None), ("mac", MAC, None), ("android", ANDROID, "裝不了"),
                                ("windows", {"chezmoi": {"os": "windows", "kernel": {"osrelease": ""}}}, None)):
            with self.subTest(env=name):
                line = next(l for l in self.labels(env) if l.startswith("codegraph "))
                if mark is None:
                    self.assertNotIn("（不建議：", line)
                    self.assertNotIn("（裝不了：", line)
                else:
                    self.assertIn(f"（{mark}：", line)

    def test_codegraph_still_brings_node_on_linux(self):
        # Windows 的 codegraph 不要 Node(#323);Linux 走 mise 的 npm backend,要 mise 一併裝 Node(#342)
        mise = '{{ includeTemplate "mise-tools" . }}'
        lines = self.chezmoi({}, "execute-template", data={"tools": ["codegraph"]}, stdin=mise).stdout.splitlines()
        self.assertIn('"node" = "lts"', lines)
        self.assertIn('"npm:@colbymchenry/codegraph" = "latest"', lines)

    def test_bottom_installs_with_mise_on_linux_and_brew_on_mac(self):
        # GitHub release 的單一執行檔:有沒有 root、是不是 Debian 系都由 mise 裝
        mise = '{{ includeTemplate "mise-tools" . }}'
        for name, env in (("ubuntu", {}), ("arm", ARM), ("fedora", FEDORA)):
            with self.subTest(env=name):
                ticked = self.chezmoi(env, "execute-template", data={"tools": ["bottom"]}, stdin=mise).stdout
                self.assertIn('"bottom" = "latest"', ticked.splitlines())
        self.assertNotIn('"bottom"', self.chezmoi({}, "execute-template", data={"tools": ["btop"]}, stdin=mise).stdout)
        brew = self.render(MAC, f"{SCRIPTS}/run_onchange_before_install-packages-darwin.sh.tmpl", ["bottom"])
        self.assertIn('brew "bottom"', brew.splitlines())
        rec = self.render(ANDROID, f"{SCRIPTS}/{RECORDER}", ["bottom"])
        self.assertIn("skip_env 'bottom'", rec)

    # ===============================================================
    # 取消勾選 mise 的工具(#330):mise install 之後 mise prune,沒有設定檔要的版本連 shim 一起刪
    # ===============================================================
    def run_mise_script(self, install_rc=0, prune_rc=0):
        """用假的 mise 跑渲染出來的 install-mise.sh,回傳 (exit code, 輸出, mise 收到的參數一行一次)。"""
        import os
        script = self.render({}, f"{SCRIPTS}/run_onchange_after_install-mise.sh.tmpl", ["bottom"])
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        log = self.dir / "mise.log"
        fake = bin_dir / "mise"
        fake.write_text(f"""#!/bin/sh
echo "$*" >> {log}
case "$1" in install) exit {install_rc};; prune) exit {prune_rc};; esac
""")
        fake.chmod(0o755)
        (self.dir / "run.sh").write_text(script)
        env = {**os.environ, "PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(self.dir)}
        r = subprocess.run(["sh", str(self.dir / "run.sh")], capture_output=True, text=True, env=env)
        calls = log.read_text().splitlines() if log.exists() else []
        return r.returncode, r.stdout + r.stderr, calls

    def test_mise_script_prunes_after_install(self):
        rc, out, calls = self.run_mise_script()
        self.assertEqual(rc, 0, out)
        self.assertEqual(calls, ["install", "prune --yes"])

    def test_mise_script_still_prunes_when_install_fails(self):
        # 裝失敗不影響清單:沒勾的工具照樣要清掉
        rc, out, calls = self.run_mise_script(install_rc=1)
        self.assertEqual(rc, 0, out)
        self.assertEqual(calls, ["install", "prune --yes"])

    def test_mise_script_prune_failure_does_not_abort_apply(self):
        rc, out, calls = self.run_mise_script(prune_rc=1)
        self.assertEqual(rc, 0, out)
        self.assertIn("mise prune", out)

    # ===============================================================
    # 朗讀指令 voice-out-speak(#291):跟著 snapserver 裝,TTS 的 edge-tts 用 uv 跑(uv 由 mise 裝),不另裝全域套件
    # ===============================================================
    def test_snapserver_installs_uv_with_mise(self):
        mise = '{{ includeTemplate "mise-tools" . }}'
        for name, env in (("ubuntu", {}), ("arm", ARM)):
            with self.subTest(env=name):
                ticked = self.chezmoi(env, "execute-template", data={"tools": ["snapserver"]}, stdin=mise).stdout
                self.assertIn('"uv" = "latest"', ticked.splitlines())
        unticked = self.chezmoi({}, "execute-template", data={"tools": ["ffmpeg"]}, stdin=mise).stdout
        self.assertNotIn('"uv"', unticked)

    def test_snapserver_installs_no_global_edge_tts(self):
        pkgs = self.render({}, f"{SCRIPTS}/run_onchange_before_install-packages.sh.tmpl", ["snapserver"])
        line = next(l for l in pkgs.splitlines() if l.startswith("for pkg in"))
        self.assertNotIn("pipx", line.replace(";", " ").split())
        script = self.render({}, f"{SCRIPTS}/run_onchange_after_install-snapserver.sh.tmpl", ["snapserver"])
        code = "\n".join(l for l in script.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotIn("pipx", code)
        self.assertNotIn("edge-tts", code)


    # ===============================================================
    # age key:init 時貼,可以留空(#455)
    # ===============================================================
    def new_age_key(self):
        """臨時 age key(chezmoi 內建的 age,不用外部 age 指令):回傳 (私鑰, 公鑰)。"""
        out = subprocess.run(["chezmoi", "age-keygen"], capture_output=True, text=True, check=True).stdout
        return (re.search(r"^AGE-SECRET-KEY-\S+$", out, re.M).group(0),
                re.search(r"^# public key: (\S+)$", out, re.M).group(1))

    def can_derive_recipient(self):
        """chezmoi 2.75 拿掉了 age-keygen -y。"""
        return "--convert" in subprocess.run(["chezmoi", "age-keygen", "--help"], capture_output=True, text=True, check=True).stdout

    def test_age_recipient_in_existing_config_is_kept(self):
        # 已經設好的機器再 init(升級 chezmoi 之後也一樣),公鑰不能不見,不然不能加密
        key, public = self.new_age_key()
        (self.dir / "key.txt").write_text(key + "\n")
        (self.dir / "none.toml").write_text(f'encryption = "age"\n[age]\nidentity = "{self.dir / "key.txt"}"\nrecipient = "{public}"\n',
                                            encoding="utf-8")
        cfg = tomllib.loads(self.init_age("", data={"ageKeyAsked": True}).stdout)
        self.assertEqual(cfg["age"], {"identity": str(self.dir / "key.txt"), "recipient": public})

    def test_age_key_left_empty_writes_no_key_and_no_identity(self):
        cfg = self.init_age("").stdout
        self.assertFalse((self.dir / "key.txt").exists())
        parsed = tomllib.loads(cfg)
        self.assertNotIn("encryption", parsed)
        self.assertNotIn("age", parsed)
        # 記成問過:之後 init 不再問
        self.assertIs(parsed["data"]["ageKeyAsked"], True)

    def test_age_key_pasted_writes_600_key_and_sets_identity(self):
        key, public = self.new_age_key()
        cfg = self.init_age(f" {key} ").stdout
        key_file = self.dir / "key.txt"
        self.assertEqual(key_file.read_text(), key + "\n")
        self.assertEqual(key_file.stat().st_mode & 0o777, 0o600)
        parsed = tomllib.loads(cfg)
        self.assertEqual(parsed["encryption"], "age")
        # chezmoi 2.75 起算不出公鑰,全新機器就不寫;解密不用它
        self.assertEqual(parsed["age"], {"identity": str(key_file)} | ({"recipient": public} if self.can_derive_recipient() else {}))
        # 別台(config 有公鑰)加密的,這份 config 解得開(內建 age)
        (self.dir / "other.toml").write_text(f'encryption = "age"\n[age]\nidentity = "{key_file}"\nrecipient = "{public}"\n', encoding="utf-8")
        enc = subprocess.run(["chezmoi", "--config", str(self.dir / "other.toml"), "encrypt"], input="Host fixture\n",
                             capture_output=True, text=True, check=True).stdout
        (self.dir / "out.toml").write_text(cfg, encoding="utf-8")
        cz = ["chezmoi", "--config", str(self.dir / "out.toml")]
        self.assertNotIn("fixture", enc)
        self.assertEqual(subprocess.run([*cz, "decrypt"], input=enc, capture_output=True, text=True,
                                        check=True).stdout, "Host fixture\n")

    def test_age_key_not_a_key_warns_and_asks_again(self):
        r = self.init_age("not-a-key")
        self.assertIn("AGE-SECRET-KEY-", r.stderr)
        self.assertFalse((self.dir / "key.txt").exists())
        parsed = tomllib.loads(r.stdout)
        self.assertNotIn("age", parsed)
        self.assertNotIn("ageKeyAsked", parsed["data"])

    def test_age_key_not_asked_again_after_left_empty(self):
        key, _ = self.new_age_key()
        cfg = self.init_age(key, data={"ageKeyAsked": True}).stdout
        self.assertFalse((self.dir / "key.txt").exists())
        self.assertNotIn("age", tomllib.loads(cfg))

    def test_age_key_on_windows_creates_parent_of_backslash_path_and_restricts_acl(self):
        """Linux 上跑不了 PowerShell:放一個假的 powershell 記下參數,檢查要它執行的指令。"""
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "powershell"
        fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{self.dir}/ps-args"\n')
        fake.chmod(0o755)
        key, _ = self.new_age_key()
        windows = {"chezmoi": {"os": "windows", "kernel": {"osrelease": ""},
                               "configFile": "C:\\Users\\u\\.config\\chezmoi\\chezmoi.toml"}}
        self.init_age(key, env=windows, path_prepend=bin_dir)
        cmd = (self.dir / "ps-args").read_text().splitlines()[-1]
        self.assertIn("New-Item -ItemType Directory -Force -Path 'C:\\Users\\u\\.config\\chezmoi'", cmd)
        # 權限只給目前使用者(Windows 沒有 600):先關掉繼承、只留本人,才寫入 key
        acl = cmd.index("icacls")
        self.assertIn("/inheritance:r", cmd[acl:])
        self.assertIn("/grant:r", cmd[acl:])
        self.assertLess(acl, cmd.index(key))

    def test_age_key_file_added_later_sets_identity_without_asking(self):
        key, public = self.new_age_key()
        (self.dir / "key.txt").write_text(key + "\n")
        cfg = tomllib.loads(self.init_age("", data={"ageKeyAsked": True}).stdout)
        self.assertEqual(cfg["encryption"], "age")
        self.assertEqual(cfg["age"].get("recipient"), public if self.can_derive_recipient() else None)

if __name__ == "__main__":
    unittest.main()
