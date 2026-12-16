"""內部 picker 用預載 template 寫入呼叫者的獨立結果,不快取環境或工具判斷。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_render_snapshot import ENVS, Renderer


PICK = '''{{- $before := toJson .cases -}}
{{- $results := list -}}
{{- range .cases -}}
  {{- $out := dict "method" "" -}}
  {{- template "tool-install-pick" (merge (dict "out" $out) .) -}}
  {{- $results = append $results $out -}}
{{- end -}}
{{- if ne $before (toJson .cases) -}}{{- fail "picker 改動了輸入" -}}{{- end -}}
{{- $results | toJson -}}'''


class ToolInstallPickTest(unittest.TestCase):
    def pick(self, cases):
        with tempfile.TemporaryDirectory() as tmp:
            r = Renderer(tmp)
            # includeTemplate 有自己的 parse 範圍;直接載入 production resolver 內的同一個 define,
            # 不另抄 picker 或用 Python 重寫裝法判斷。
            resolver = (r.source / "home/.chezmoitemplates/tool-install").read_text()
            marker = '{{- define "tool-install-pick" -}}'
            helpers = marker + resolver.split(marker, 1)[1]
            return json.loads(r.run(dict(ENVS["debian-root"], cases=cases), "execute-template", helpers + PICK))

    def case(self, os_name="linux", root=True, spec=None):
        return {"name": "fixture", "os": os_name, "have": {"root": True} if root else {},
                "own": "/not-mise", "table": {"methods": {"apt": {"needs": ["root"]}}},
                "spec": spec or {"install": {"linux": ["apt", "mise"], "windows": ["winget"],
                                           "android": ["pkg"]}, "apt": ["fixture-apt"],
                                 "winget": ["Fixture.Tool"], "pkg": ["fixture-pkg"],
                                 "mise": {"tool": "fixture"}}}

    def test_environment_and_root_inputs_do_not_leak_between_calls(self):
        cases = [self.case(), self.case(root=False), self.case("windows"), self.case("android")]
        expected = [{"method": "apt", "packages": ["fixture-apt"]},
                    {"method": "mise", "mise": {"tool": "fixture", "version": "latest", "options": {}}},
                    {"method": "winget", "packages": ["Fixture.Tool"]},
                    {"method": "pkg", "packages": ["fixture-pkg"]}]
        self.assertEqual(self.pick(cases + cases[::-1]), expected + expected[::-1])

    def test_missing_method_does_not_keep_previous_packages(self):
        cases = [self.case(), self.case(spec={"install": {}}), self.case(root=False)]
        got = self.pick(cases)
        self.assertEqual(got[1], {"method": ""})
        self.assertNotIn("packages", got[2])

    def test_official_installer_is_selected_for_each_os(self):
        spec = {"install": {"linux": ["official"], "windows": ["official"]},
                "official": {"sh": {"url": "https://example.com/install.sh"},
                             "ps1": {"url": "https://example.com/install.ps1"}}}
        got = self.pick([self.case(spec=spec), self.case("windows", spec=spec), self.case(spec=spec)])
        self.assertEqual([g["official"]["kind"] for g in got], ["sh", "ps1", "sh"])
        self.assertEqual(got[0], got[2])
        self.assertNotEqual(got[0]["official"]["url"], got[1]["official"]["url"])

    def test_system_path_is_checked_again_for_each_own_directory(self):
        spec = {"install": {"linux": ["system", "mise"]}, "cmd": "sh", "mise": {"tool": "fixture"}}
        a = self.case(spec=spec)
        b = self.case(spec=spec)
        b["own"] = "/"  # renderer 的 sh 一定在絕對路徑內,當作 mise 自己的工具排除
        got = self.pick([a, b, a])
        self.assertEqual([g["method"] for g in got], ["system", "mise", "system"])
