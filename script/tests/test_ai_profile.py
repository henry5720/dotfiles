#!/usr/bin/env python3
"""共用 roots profile routing 的 fixture tests。"""
import json
import os
import stat
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "home/dot_local/bin/executable_ai-profile"


class AiProfileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"; self.bin.mkdir()
        self.home = self.root / "home"; self.home.mkdir()
        self.project = self.root / "project"; self.project.mkdir()
        for name in ("codex-work", "codex-personal", "opencode-work", "opencode-personal"):
            (self.bin / name).symlink_to(LAUNCHER)
        self.write_fake("codex", "#!/bin/sh\nif [ \"$1\" = login ] && [ \"$2\" = status ]; then printf 'chatgpt\\n'; exit 0; fi\nprintf '%s\\n' \"$*\"\nprintf 'CODEX_HOME=%s\\n' \"${CODEX_HOME-}\"\nexit 7\n")
        self.write_fake("opencode", "#!/usr/bin/env python3\nimport json,os,sys\nprint(json.dumps({'argv':sys.argv[1:],'config':os.environ.get('OPENCODE_CONFIG_DIR',''),'content':os.environ.get('OPENCODE_CONFIG_CONTENT',''),'tui':os.environ.get('OPENCODE_TUI_CONFIG',''),'preset':os.environ.get('OH_MY_OPENCODE_SLIM_PRESET',''),'file':os.environ.get('OPENCODE_CONFIG','')}))\nraise SystemExit(7)\n")

    def tearDown(self): self.tmp.cleanup()

    def write_fake(self, name, body):
        path = self.bin / name; path.write_text(body, encoding="utf-8"); path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def invoke(self, name, *args, extra=None):
        env = os.environ.copy(); env.update({"HOME": str(self.home), "PATH": f"{self.bin}:{env['PATH']}", "CODEX_HOME": str(self.home / ".codex"), "XDG_CONFIG_HOME": str(self.home / ".config"), "OPENAI_API_KEY": "fixture"})
        if extra: env.update(extra)
        return subprocess.run([str(self.bin / name), *args], cwd=self.project, env=env, text=True, capture_output=True)

    def write_codex_profile(self, model="gpt-personal"):
        path = self.home / ".codex"; path.mkdir(exist_ok=True); (path / "personal.config.toml").write_text(f'model = "{model}"\nmodel_provider = "openai"\n', encoding="utf-8")

    def write_opencode_route(self):
        path = self.home / ".config/opencode/routes/personal"; path.mkdir(parents=True)
        (path / "opencode.json").write_text('{"model":"openai/personal","agents":{"title":{"model":"openai/small"}}}', encoding="utf-8")
        (path / "oh-my-opencode-slim.json").write_text('{"presets":{"personal":{}},"council":{"presets":{"personal":{"terra":{"model":"openai/personal"},"sol":{"model":"openai/sol"},"luna":{"model":"openai/luna"}}}}}', encoding="utf-8")

    def test_codex_work_passes_argv_and_shared_root(self):
        result = self.invoke("codex-work", "exec", "hello"); self.assertEqual(result.returncode, 7); self.assertIn("exec hello", result.stdout); self.assertIn("CODEX_HOME=" + str(self.home / ".codex"), result.stdout)

    def test_codex_personal_profile_and_empty_gate(self):
        result = self.invoke("codex-personal", "exec", "hello"); self.assertEqual(result.returncode, 2); self.assertIn("data.aiPersonal.codexModel", result.stderr)
        self.write_codex_profile(); result = self.invoke("codex-personal", "exec", "hello"); self.assertEqual(result.returncode, 7); self.assertIn("--profile personal exec hello", result.stdout)
        result = self.invoke("codex-personal"); self.assertEqual(result.returncode, 7); self.assertIn("--profile personal", result.stdout)

    def test_codex_personal_keeps_user_flags_and_open_code_c_is_not_rejected(self):
        self.write_codex_profile(); result = self.invoke("codex-personal", "-c", 'model="other"'); self.assertEqual(result.returncode, 7); self.assertIn("--profile personal -c model=", result.stdout)
        self.write_opencode_route(); result = self.invoke("opencode-personal", "-c", "run"); self.assertEqual(result.returncode, 7)

    def test_opencode_personal_route_overlay_and_no_runtime_write(self):
        self.write_opencode_route(); before = sorted(str(p.relative_to(self.home)) for p in self.home.rglob("*"))
        result = self.invoke("opencode-personal", "run", "hello", extra={"OPENCODE_CONFIG_CONTENT": '{"theme":"neutral"}'})
        self.assertEqual(result.returncode, 7); payload = json.loads(result.stdout); self.assertIn("routes/personal", payload["config"]); content = json.loads(payload["content"]); self.assertEqual(content["theme"], "neutral")
        # OpenCode 2 的鍵(#407):只放行 openai,title 用 route 的 model
        self.assertEqual(content["policies"], [{"action": "provider.use", "resource": "*", "effect": "deny"}, {"action": "provider.use", "resource": "openai", "effect": "allow"}])
        self.assertEqual(content["agents"]["title"]["model"], "openai/small"); self.assertNotIn("enabled_providers", content)
        # OPENCODE_CONFIG_DIR 在 V2 取代 global 那層,global 的 opencode.json 用 OPENCODE_CONFIG 疊回;--standalone 不連共用服務
        self.assertEqual(payload["file"], str(self.home / ".config/opencode/opencode.json")); self.assertEqual(payload["argv"], ["--standalone", "run", "hello"])
        self.assertEqual(before, sorted(str(p.relative_to(self.home)) for p in self.home.rglob("*")))

    def test_opencode_personal_ready_empty_argv_and_work_resets_route_overrides(self):
        self.write_opencode_route(); result = self.invoke("opencode-personal")
        self.assertEqual(result.returncode, 7)
        result = self.invoke("opencode-work", "--help", extra={"OPENCODE_CONFIG_DIR": "personal", "OPENCODE_TUI_CONFIG": "personal", "OH_MY_OPENCODE_SLIM_PRESET": "personal"})
        self.assertEqual(result.returncode, 7)

    def test_personal_help_login_models_no_model_injection(self):
        self.write_opencode_route()
        for name, args in (("opencode-personal", ("auth", "login")), ("opencode-personal", ("models",))):
            result = self.invoke(name, *args); self.assertEqual(result.returncode, 7); self.assertNotIn("--model", result.stdout)

    def test_codex_personal_login_status_is_native_and_safe(self):
        # fixture 只模擬 status；不建立 auth 檔，也不會執行 login/logout。
        result = self.invoke("codex-personal", "login", "status")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "chatgpt\n")
        self.assertEqual(result.stderr, "")

    def test_codex_personal_logout_is_native(self):
        result = self.invoke("codex-personal", "logout")
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stdout.splitlines()[0], "logout")

    def test_opencode_login_uses_pure_and_clears_route_environment(self):
        for args in (("auth", "login"), ("providers", "login")):
            result = self.invoke("opencode-personal", *args, extra={"OPENCODE_CONFIG": "bad", "OPENCODE_CONFIG_DIR": "bad", "OPENCODE_TUI_CONFIG": "bad", "OPENCODE_CONFIG_CONTENT": "bad", "OH_MY_OPENCODE_SLIM_PRESET": "bad"})
            self.assertEqual(result.returncode, 7)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["argv"], list(args))
            self.assertEqual(payload["config"], "")
            self.assertEqual(payload["file"], "")
            self.assertEqual(payload["content"], "")
            self.assertEqual(payload["tui"], "")
            self.assertEqual(payload["preset"], "")

    def test_templates_missing_full_and_reinit(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "data.toml"; cfg.write_text("", encoding="utf-8")
            for relative in ("home/dot_config/opencode/routes/personal/opencode.json.tmpl", "home/dot_config/opencode/routes/personal/oh-my-opencode-slim.json.tmpl"):
                subprocess.run(["chezmoi", "--source", str(ROOT), "--config", str(cfg), "execute-template"], input=(ROOT / relative).read_bytes(), check=True, stdout=subprocess.DEVNULL)
            cfg.write_text('[data]\ncodeServerPassword="x"\ncodexLbApiKey="x"\ncontext7ApiKey=""\ngitUserName="x"\ngitUserEmail="x@y.invalid"\n[data.aiPersonal]\ncodexModel="keep-codex"\n', encoding="utf-8")
            output = subprocess.check_output(["chezmoi", "--source", str(ROOT), "--no-tty", "--config", str(cfg), "execute-template", "--init"], input=(ROOT / "home/.chezmoi.toml.tmpl").read_bytes()).decode()
            self.assertIn("keep-codex", output)
            self.assertNotIn("models", output)

    def test_personal_route_names_and_global_symlinks(self):
        # OpenCode 2 的 OPENCODE_CONFIG_DIR 取代 global 目錄(#407):global 的 plugins(herdr-agent-state.js)、cli.json(TUI plugin)連回去
        self.assertIn("{{ .chezmoi.homeDir }}", (ROOT / "home/dot_config/opencode/routes/personal/symlink_plugins.tmpl").read_text())
        self.assertFalse((ROOT / "home/dot_config/opencode/routes/personal/symlink_tui.jsonc.tmpl").exists())
        self.assertNotIn("acpAgents", (ROOT / "home/dot_config/opencode/routes/personal/oh-my-opencode-slim.json.tmpl").read_text())
        self.assertIn("{{ .chezmoi.homeDir }}", (ROOT / "home/dot_config/opencode/routes/personal/symlink_skills.tmpl").read_text())

    def test_cli_json_symlink_only_when_global_exists(self):
        # global 的 cli.json 不是每台都有,沒有時不建 symlink(#442)
        template = (ROOT / "home/dot_config/opencode/routes/personal/symlink_cli.json.tmpl").read_bytes()
        with tempfile.TemporaryDirectory() as home:
            cfg = Path(home) / "data.toml"; cfg.write_text("", encoding="utf-8")
            render = lambda: subprocess.check_output(["chezmoi", "--source", str(ROOT), "--config", str(cfg), "execute-template"], input=template, env={**os.environ, "HOME": home}).decode()
            self.assertEqual(render().strip(), "")
            target = Path(home) / ".config/opencode/cli.json"; target.parent.mkdir(parents=True); target.write_text("{}", encoding="utf-8")
            self.assertEqual(render().strip(), str(target))

    def test_rendered_personal_route_models_and_common_role_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "data.toml"
            cfg.write_text("", encoding="utf-8")
            rendered = json.loads(subprocess.check_output(["chezmoi", "--source", str(ROOT), "--config", str(cfg), "execute-template"], input=(ROOT / "home/dot_config/opencode/routes/personal/oh-my-opencode-slim.json.tmpl").read_bytes()))
        roles = rendered["presets"]["personal"]
        self.assertEqual(set(roles), {"orchestrator", "oracle", "council", "explorer", "designer", "fixer"})
        def head(model):
            while not isinstance(model, str):
                model = model[0]
            return model.split("/", 1)[1]
        company = json.loads((ROOT / "home/dot_config/opencode/oh-my-opencode-slim.json").read_text())
        self.assertEqual(roles["orchestrator"]["model"], "openai/" + head(company["presets"]["teamsync"]["orchestrator"]["model"]))
        self.assertEqual(roles["oracle"]["model"], "openai/" + head(company["presets"]["teamsync"]["oracle"]["model"]))
        self.assertTrue(all(role["model"].startswith("openai/") for role in roles.values()))
        self.assertNotIn("acpAgents", rendered); self.assertEqual(rendered["fallback"]["enabled"], False)
        # OpenCode 2 之後不再固定 3.0.7(#407)
        self.assertEqual(rendered["autoUpdate"], True)
        self.assertIn("@latest/", rendered["$schema"])
        self.assertEqual(company["autoUpdate"], True)
        # skills、mcps 沒寫的用 OMO 預設;有寫的(oracle 的 skills)照搬
        for name in ("orchestrator", "oracle"):
            for key in ("skills", "mcps"):
                self.assertEqual(roles[name].get(key), company["presets"]["teamsync"][name].get(key), (name, key))

    def test_personal_omo_include_inherits_changed_company_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            source = Path(d); company_path = source / "dot_config/opencode/oh-my-opencode-slim.json"
            company_path.parent.mkdir(parents=True)
            company = json.loads((ROOT / "home/dot_config/opencode/oh-my-opencode-slim.json").read_text())
            company["presets"]["teamsync"]["orchestrator"]["skills"] = ["fixture-common-skill"]
            company["presets"]["teamsync"]["orchestrator"]["mcps"] = ["fixture-common-mcp"]
            company["presets"]["teamsync"]["orchestrator"]["variant"] = "fixture-variant"
            company_path.write_text(json.dumps(company), encoding="utf-8")
            template = source / "route.tmpl"
            template.write_bytes((ROOT / "home/dot_config/opencode/routes/personal/oh-my-opencode-slim.json.tmpl").read_bytes())
            cfg = source / "data.toml"; cfg.write_text("", encoding="utf-8")
            rendered = subprocess.check_output(["chezmoi", "--source", str(source), "--config", str(cfg), "execute-template"], input=template.read_bytes())
            output = json.loads(rendered)
            self.assertEqual(output["presets"]["personal"]["orchestrator"]["skills"], ["fixture-common-skill"])
            self.assertEqual(output["presets"]["personal"]["orchestrator"]["mcps"], ["fixture-common-mcp"])
            self.assertEqual(output["presets"]["personal"]["orchestrator"]["variant"], "fixture-variant")

    def test_personal_core_route_uses_shared_company_role_models(self):
        with tempfile.TemporaryDirectory() as d:
            source = Path(d)
            company_path = source / "dot_config/opencode/oh-my-opencode-slim.json"
            company_path.parent.mkdir(parents=True)
            company = json.loads((ROOT / "home/dot_config/opencode/oh-my-opencode-slim.json").read_text())
            # personal 固定鏡射 teamsync,不是公司目前 active 的 preset(可能包含非 OpenAI 模型)。
            # active 放不同假值,同時抓到 fixture 覆蓋錯位置與樣板誤改跟隨 active 的退步。
            company["preset"] = "fixture-active"
            company["presets"]["fixture-active"] = json.loads(json.dumps(company["presets"]["teamsync"]))
            company["presets"]["fixture-active"]["orchestrator"]["model"] = "opencode-go/fixture-decoy-main"
            company["presets"]["fixture-active"]["explorer"]["model"] = "opencode-go/fixture-decoy-small"
            company["presets"]["teamsync"]["orchestrator"]["model"] = "codex-lb-gcp/fixture-main"
            company["presets"]["teamsync"]["explorer"]["model"] = "codex-lb-gcp/fixture-small"
            company["presets"]["teamsync"]["orchestrator"]["skills"] = ["fixture-shared-skill"]
            company["presets"]["teamsync"]["orchestrator"]["mcps"] = ["fixture-shared-mcp"]
            company["council"]["default_preset"] = "fixture-council"
            company["council"]["presets"]["fixture-council"] = {
                "terra": {"model": "codex-lb-gcp/fixture-terra"},
                "sol": {"model": "codex-lb-gcp/fixture-sol"},
                "luna": {"model": "codex-lb-gcp/fixture-luna"},
            }
            company["autoUpdate"] = False
            company["$schema"] = "https://unpkg.com/oh-my-opencode-slim@3.0.3/oh-my-opencode-slim.schema.json"
            company_path.write_text(json.dumps(company), encoding="utf-8")
            cfg = source / "data.toml"
            cfg.write_text("", encoding="utf-8")
            core = json.loads(subprocess.check_output(["chezmoi", "--source", str(source), "--config", str(cfg), "execute-template"], input=(ROOT / "home/dot_config/opencode/routes/personal/opencode.json.tmpl").read_bytes()))
            omo = json.loads(subprocess.check_output(["chezmoi", "--source", str(source), "--config", str(cfg), "execute-template"], input=(ROOT / "home/dot_config/opencode/routes/personal/oh-my-opencode-slim.json.tmpl").read_bytes()))
        self.assertEqual(core["model"], "openai/fixture-main")
        self.assertEqual(core["agents"]["title"]["model"], "openai/fixture-small")
        self.assertEqual(omo["presets"]["personal"]["orchestrator"]["model"], "openai/fixture-main")
        self.assertEqual(omo["council"]["presets"]["personal"]["terra"]["model"], "openai/fixture-terra")
        self.assertEqual(omo["council"]["presets"]["personal"]["sol"]["model"], "openai/fixture-sol")
        self.assertEqual(omo["council"]["presets"]["personal"]["luna"]["model"], "openai/fixture-luna")
        self.assertEqual(omo["presets"]["personal"]["orchestrator"]["skills"], ["fixture-shared-skill"])
        self.assertEqual(omo["presets"]["personal"]["orchestrator"]["mcps"], ["fixture-shared-mcp"])
        self.assertEqual(omo["autoUpdate"], False)
        self.assertEqual(omo["$schema"], company["$schema"])

    def test_personal_codex_config_renders_valid_and_idempotent_toml(self):
        # modify-template(#421):把現有內容放到暫存家目錄,用 chezmoi cat 算出 apply 會寫的內容
        cfg = self.root / "data.toml"
        cfg.write_text('[data.aiPersonal]\ncodexModel="gpt-6-astra"\n', encoding="utf-8")
        target = self.home / ".codex/personal.config.toml"
        target.parent.mkdir(parents=True)

        def cat(existing):
            target.write_text(existing, encoding="utf-8")
            return subprocess.check_output([
                "chezmoi", "--no-tty", "--source", str(ROOT), "--config", str(cfg), "--destination", str(self.home),
                "--override-data", json.dumps({"chezmoi": {"homeDir": str(self.home)}, "tools": ["codex"]}), "cat", str(target),
            ], stdin=subprocess.DEVNULL).decode()

        existing = '[skills]\nstate = "keep"\n\n[[skills.config]]\npath = "/tmp/other/SKILL.md"\nenabled = true\n\n'
        first = cat(existing)
        self.assertEqual(cat(first), first)
        parsed = tomllib.loads(first)
        self.assertEqual(parsed["model"], "gpt-6-astra")
        self.assertEqual(parsed["skills"]["state"], "keep")
        self.assertEqual(parsed["skills"]["config"], [{"path": "/tmp/other/SKILL.md", "enabled": True}])

if __name__ == "__main__": unittest.main()
