"""真 Skillshare／OpenCode 的隔離 Windows spawn 實驗，不部署日常配置。"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import yaml
from windows_process_job import WindowsProcessJob
from opencode_native_lease import probe
from native_compiler_matrix import check_compiler_matrix
from native_resolver_checks import check_resolver
from native_job_limit_prototype import prototype
from native_lifecycle_regression import regression
from unicode_compiler_probe import probe_compiler
from native_launcher_checks import check_launcher, check_real_cli, check_gateway_bytes

JOB = None


def is_connected(stdout):
    plain = re.sub(r"\x1b\[[0-9;]*m", "", stdout)
    return bool(re.search(r"(?m)^\s*✓\s+windows-mcp\s+connected\s*$", plain))


def run(argv, env, cwd, *, timeout=80, stdin=None, check=True, log=True, creationflags=0):
    started = time.monotonic()
    proc = JOB.popen(argv, env=env, cwd=cwd, creationflags=creationflags, stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        stdout, stderr = proc.communicate(stdin, timeout=timeout)
    finally:
        if proc.poll() is None:
            JOB.terminate()
            proc.wait(timeout=15)
    result = {"argv": argv, "exit": proc.returncode, "stdout": stdout, "stderr": stderr,
              "elapsed_seconds": round(time.monotonic() - started, 3)}
    print(json.dumps(result if log else {"argv": argv, "exit": proc.returncode}, ensure_ascii=False), flush=True)
    if check and proc.returncode:
        raise RuntimeError(f"command exit={proc.returncode}")
    return result


def render(args, env, root):
    config = root / "empty-chezmoi.toml"
    config.write_text("", encoding="utf-8")
    template = (args.dotfiles / "home/.chezmoiscripts/run_after_zy-device-entry.ps1.tmpl").read_text(encoding="utf-8")
    return run([str(args.chezmoi), "--no-tty", "--source", str(args.dotfiles),
                "--config", str(config), "--destination", env["USERPROFILE"],
                "--persistent-state", str(root / "chezmoi-state.boltdb"),
                "--override-data", json.dumps({"tools":["agent-config"]}), "execute-template"],
               env, root, stdin=template, log=False)["stdout"]


def main():
    global JOB
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    for key in ("source", "dotfiles", "root", "uv", "opencode", "skillshare", "chezmoi", "mise", "git"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument('--compiler-matrix-only', action='store_true')
    parser.add_argument('--job-limit-prototype-only', action='store_true')
    parser.add_argument('--lifecycle-regression-only', action='store_true')
    parser.add_argument('--unicode-compiler-probe-only', action='store_true')
    args = parser.parse_args()
    root = args.root.resolve()
    assert os.name == "nt", "Native Windows only; no POSIX substitution"
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
        "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "UV_CACHE_DIR",
        "UV_PYTHON_INSTALL_DIR", "UV_TOOL_DIR", "UV_TOOL_BIN_DIR", "UV_NO_CONFIG", "UV_PYTHON_PREFERENCE",
        "UV_PYTHON_DOWNLOADS", "UV_PYTHON_INSTALL_REGISTRY", "DOTFILES_SHA", "CONSUMER_SHA"}}
    for name in ('TEMP', 'TMP', 'HOME', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA',
                 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_STATE_HOME', 'XDG_CACHE_HOME',
                 'UV_CACHE_DIR', 'UV_PYTHON_INSTALL_DIR', 'UV_TOOL_DIR', 'UV_TOOL_BIN_DIR'):
        assert Path(env[name]).resolve().is_relative_to(root), 'Refuse non-isolated ' + name
    # Bootstrap／harness 自己用 UTF-8；被測入口不可靠測試偷偷設定 Python encoding。
    env["NO_COLOR"] = "1"
    # 受控 PATH 不等於刪掉 Windows executable extension 契約；不繼承使用者自訂副檔名。
    env["PATHEXT"] = ".COM;.EXE;.BAT;.CMD"
    # 官方 server-process.ts 的控制；禁用 upward project scan 與模型抓取，不讀 host project 設定。
    env["OPENCODE_CONFIG_PROJECT_DISABLE"] = "1"
    env["OPENCODE_DISABLE_MODELS_FETCH"] = "1"
    system_config = Path(env["SYSTEMROOT"]).anchor + "ProgramData/opencode"
    assert not Path(system_config).exists(), "Refuse to inspect host system OpenCode config"
    assert "PYTHONUTF8" not in env and "PYTHONIOENCODING" not in env
    source = Path(env["APPDATA"]) / "skillshare"
    shutil.copytree(args.source / "skills/remote-access", source / "skills/remote-access")
    if (args.source / "skills/device-access").is_dir():
        shutil.copytree(args.source / "skills/device-access", source / "skills/device-access")
    config_dir = root / "opencode config 空白"
    config_dir.mkdir()
    env["OPENCODE_CONFIG_DIR"] = str(config_dir)
    bin_dir = Path(env["LOCALAPPDATA"]) / "Programs/skillshare"
    bin_dir.mkdir(parents=True)
    shutil.copyfile(args.skillshare, bin_dir / "skillshare.exe")
    env["PATH"] = os.pathsep.join([str(bin_dir), str(args.uv.parent), str(Path(env["SYSTEMROOT"]) / "System32")])
    cwd = root / "unrelated cwd 雪"
    cwd.mkdir()
    env["NATIVE_MCP_LOG"] = str(root / "backend.jsonl")
    env["NATIVE_MCP_WIRE"] = str(root / "wire.jsonl")
    # 使用候選的真 fake server；只加 stdio 稽核，不替換 gateway／native adapter。
    backend = root / "backend 空白.py"
    backend.write_text('''import json, os, runpy, sys
from pathlib import Path
wire=Path(os.environ["NATIVE_MCP_WIRE"])
class Input:
 def __iter__(self):
  for line in sys.__stdin__:
   req=json.loads(line)
   with wire.open("a",encoding="utf-8") as f: f.write(json.dumps({"method":req.get("method")})+"\\n")
   yield line
sys.stdin=Input()
runpy.run_path(os.environ["NATIVE_MCP_SERVER"],run_name="__main__")
''', encoding="utf-8")
    env["NATIVE_MCP_SERVER"] = str(args.source / "tests/fixtures/native_mcp_server.py")
    services = yaml.safe_load((source / "skills/remote-access/services.example.yaml").read_text(encoding="utf-8"))
    services["services"]["windows-mcp"]["proxy"] = {"local_stdio_windows": {
        "command": sys.executable, "args": [str(backend), "serve", "--transport", "stdio"]}}
    services_file = root / "services 空白.yaml"
    services_file.write_text(yaml.safe_dump(services, allow_unicode=True), encoding="utf-8")
    env["REMOTE_ACCESS_SERVICES"] = str(services_file)
    # 真來源的原 server definition → 真 Skillshare；不手寫 OpenCode 的 command／schema。
    portable = yaml.safe_load((args.source / "mcp.yaml").read_text(encoding="utf-8"))["servers"]["windows-mcp"]
    assert portable["command"] in ("remote-access", "device-access")
    assert portable["args"] == ["mcp", "windows-mcp"]
    portable["targets"] = ["opencode"]
    (source / "mcp.yaml").write_text(yaml.safe_dump({"servers": {"windows-mcp": portable}}), encoding="utf-8")
    # XDG_CONFIG_HOME 有設定時真 Skillshare 優先讀它；source 仍明確在 APPDATA，不混淆兩個位置。
    skillshare_config = Path(env["XDG_CONFIG_HOME"]) / "skillshare" / "config.yaml"
    skillshare_config.parent.mkdir(parents=True)
    skillshare_config.write_text(yaml.safe_dump({"git_root": "root", "sources": {
        "skills": str(source / "skills"), "mcp": str(source / "mcp.yaml")},
        "targets": {}, "mcp": {"targets": ["opencode"]}}), encoding="utf-8")
    JOB = WindowsProcessJob()
    try:
        if args.unicode_compiler_probe_only:
            powershell = str(Path(env['SYSTEMROOT']) / 'System32/WindowsPowerShell/v1.0/powershell.exe')
            probe_compiler(run,powershell,args,root,env,cwd,source)
            return
        if args.lifecycle_regression_only:
            powershell = str(Path(env['SYSTEMROOT']) / 'System32/WindowsPowerShell/v1.0/powershell.exe')
            regression(JOB, run, powershell, args.dotfiles, root, source, args.uv, args.git, env, cwd)
            return
        if args.job_limit_prototype_only:
            powershell = str(Path(env['SYSTEMROOT']) / 'System32/WindowsPowerShell/v1.0/powershell.exe')
            prototype(JOB, run, powershell, args.dotfiles, root, env, cwd)
            print('DIAGNOSTIC_ONLY=job-limit; production lifecycle NOT_FIXED; MCP NOT_RUN', flush=True)
            return
        if args.compiler_matrix_only:
            powershell = str(Path(env['SYSTEMROOT']) / 'System32/WindowsPowerShell/v1.0/powershell.exe')
            results = check_compiler_matrix(run, args.dotfiles, powershell, env, root, cwd)
            print('DIAGNOSTIC_ONLY=compiler-matrix; MCP full chain NOT_RUN', flush=True)
            if any(r['result'] != 'PASS' for r in results):
                raise RuntimeError('Compiler matrix has FAIL; Unicode TEMP support not established')
            return
        matrix = check_compiler_matrix(run,args.dotfiles,
                   str(Path(env['SYSTEMROOT']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'),env,root,cwd)
        assert all(row['result']=='PASS' for row in matrix), matrix
        for tool, version in ((args.opencode, "2.5.1"), (args.skillshare, "0.38.6"), (args.uv, "0.13.16")):
            identity = run([str(tool), "--version"], env, cwd)
            assert version in identity["stdout"] + identity["stderr"], identity
        run([str(args.skillshare), "sync", "mcp", "-g"], env, cwd)
        generated = json.loads((config_dir / "opencode.json").read_text(encoding="utf-8"))
        mcp = generated["mcp"]
        row = mcp.get("servers", mcp)["windows-mcp"]
        assert row["command"] == [portable["command"], "mcp", "windows-mcp"], row
        print("GENERATED_ARGV=" + json.dumps(row["command"], ensure_ascii=False))
        raw_config = (config_dir / "opencode.json").read_bytes()
        # raw Skillshare 產物先驗；等待真 event 後應列出 server，只因入口缺失而 failed。
        baseline = probe(JOB, run, args.opencode, env, cwd, root, "raw-missing-entry")
        assert "windows-mcp" in baseline["stdout"] and "failed" in baseline["stdout"]
        assert not is_connected(baseline["stdout"]), "Baseline unexpectedly connected"
        assert not Path(env["NATIVE_MCP_LOG"]).exists(), "Baseline launched backend"
        print("GREEN=RAW_GENERATION_LOADED; RED=MISSING_NATIVE_ENTRY")
        # CLI bridge 只是診斷對照，不能替 raw 產物背書，也不接入 production。
        try:
            run([str(args.opencode), "mcp", "add", "--global", "windows-mcp", "--", *row["command"]], env, cwd)
            native = json.loads((config_dir / "opencode.json").read_text(encoding="utf-8"))
            assert native["mcp"]["servers"]["windows-mcp"]["command"] == row["command"]
            bridged = probe(JOB, run, args.opencode, env, cwd, root, "bridge-missing-entry")
            assert "windows-mcp" in bridged["stdout"] and "failed" in bridged["stdout"]
            print("GREEN=FIXTURE_CLI_BRIDGE_LOADED; not production")
        finally:
            (config_dir / "opencode.json").write_bytes(raw_config)
        assert not Path(env["NATIVE_MCP_LOG"]).exists(), "Bridge unexpectedly launched backend"
        entry = portable["command"]
        # 最小 offline probe：同一個已存在 UV 路徑，只測 batch 讀取，不啟 UV、不改 codepage。
        assert args.uv.is_file()
        cmd = str(Path(env["SYSTEMROOT"]) / "System32/cmd.exe")
        run([cmd, "/d", "/c", "chcp"], env, cwd)
        run([cmd, "/d", "/c", "chcp"], env, cwd, creationflags=0x08000000)
        path_probe = bin_dir / "native-path-probe.cmd"
        path_probe.write_text('@echo off\nif exist "' + str(args.uv) + '" (exit /b 0) else (exit /b 127)\n',
                              encoding="utf-8", newline="\r\n")
        cmd_signal = run([cmd, "/d", "/c", path_probe.name], env, bin_dir, check=False, creationflags=0x08000000)
        print("CMD_PATH_SIGNAL=" + json.dumps({"python_exists": True, "batch_encoding": "utf-8",
                                               "exit": cmd_signal["exit"]}), flush=True)
        # 用既有 WinPS5.1 編譯固定 repo source，路徑只進 manifest data，不拼程式碼。
        powershell = str(Path(env["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe")
        regression(JOB, run, powershell, args.dotfiles, root, source, args.uv, args.git, env, cwd)
        production = render(args, env, root)
        assert production.isascii()
        production_path = root / "production-installer.ps1"
        production_path.write_text(production, encoding="ascii")
        parse_command = ('$errors=$null; $tokens=$null; [Management.Automation.Language.Parser]::ParseFile('
                         '$env:NATIVE_PRODUCTION_SCRIPT,[ref]$tokens,[ref]$errors)|Out-Null; '
                         'if($errors.Count){throw ($errors|Out-String)}')
        run([powershell, "-NoProfile", "-NonInteractive", "-Command", parse_command],
            {**env, "NATIVE_PRODUCTION_SCRIPT":str(production_path)}, cwd)
        print("GREEN=PRODUCTION_TEMPLATE_ASCII_WINPS51_PARSED; resolver not executed", flush=True)
        run([powershell, "-NoProfile", "-NonInteractive", "-File",
             str(args.dotfiles / "script/tests/compile-windows-device-entry.ps1"), "-Uv", str(args.uv),
             "-SourceRoot", str(source), "-Destination", str(bin_dir), "-Entries", entry], env, cwd)
        installer_args = [powershell, '-NoProfile', '-NonInteractive', '-File',
                          str(args.dotfiles / 'script/tests/compile-windows-device-entry.ps1'),
                          '-Uv', str(args.uv), '-SourceRoot', str(source), '-Destination', str(bin_dir), '-Entries', entry]
        checks_args = [powershell, '-NoProfile', '-NonInteractive', '-File',
                       str(args.dotfiles / 'script/tests/windows-device-installer-checks.ps1'),
                       '-Uv', str(args.uv), '-SourceRoot', str(source), '-Entries', entry]
        run(checks_args, env, cwd)
        run([powershell,'-NoProfile','-NonInteractive','-File',
             str(args.dotfiles / 'script/tests/windows-unicode-compiler-checks.ps1'),
             '-Uv',str(args.uv),'-SourceRoot',str(source)],env,cwd,timeout=80)
        requirements = source / 'skills/remote-access/scripts/requirements-mcp.txt'
        original_requirements = requirements.read_bytes()
        try:
            crashed = run([*checks_args, '-CrashPublish'], env, cwd, check=False)
            assert crashed['exit'] == 71, crashed
            assert (bin_dir / 'device-entry-update.json').is_file(), 'Crash did not retain recovery journal'
            owned = json.loads((bin_dir / 'device-entry-owned.json').read_text(encoding='utf-8'))
            for name in owned['entries']:
                guarded = run([str(bin_dir / (name + '.exe')), '--help'], env, cwd,
                              check=False, creationflags=0x08000000)
                assert guarded['exit'] == 75 and guarded['stdout'] == '', guarded
            run(installer_args, env, cwd)
            assert not (bin_dir / 'device-entry-update.json').exists(), 'Recovery did not clear pair gate'
            print('GREEN=CRASH_JOURNAL_PAIR_GATE_AND_NEXT_INSTALL_RECOVERY', flush=True)
        finally:
            requirements.write_bytes(original_requirements)
        run(installer_args, env, cwd)
        assert requirements.read_bytes() == original_requirements
        if entry == 'device-access':
            check_resolver(run, args.mise, args.uv, powershell, production_path, args.dotfiles,
                           env, root, cwd, source, bin_dir)
            run(installer_args, env, cwd)
        else:
            print('NOT_TESTED=rendered hook resolver success; A lacks required device entry', flush=True)
        launcher = bin_dir / (entry + ".exe")
        assert launcher.is_file()
        # 與 harness bootstrap 不同的空 cache，讓真 launcher 自己重建 source requirements。
        env["UV_CACHE_DIR"] = str(root / "launcher cold cache")
        # 同一 v1 argv 的直接UV對照，使用另一個空cache，不替native冷啟動暖cache。
        direct = run([str(args.uv), "run", "--quiet", "--no-project", "--python", ">=3.11",
                      "--with-requirements", str(source / "skills/remote-access/scripts/requirements-mcp.txt"),
                      "python", "-B", str(source / "skills" / entry / "scripts" / entry), "--help"],
                     {**env, "UV_CACHE_DIR": str(root / "direct uv cold cache")}, cwd, creationflags=0x08000000)
        assert direct["stdout"], "Direct UV source help must produce output"
        # 先量冷啟動CLI，不讓MCP client的request timeout掩蓋stdio／依賴／argv問題。
        expected_entries = ["remote-access"]
        if (source / "skills/device-access/scripts/device-access").is_file():
            expected_entries.append("device-access")
        else:
            print("NOT_TESTED=device-access; absent from this fixed A candidate", flush=True)
        for name in expected_entries:
            exe = bin_dir / (name + ".exe")
            assert exe.is_file(), "Required compatibility launcher missing: " + name
            check_real_cli(run, exe, services_file, env, cwd)
            check_launcher(JOB, run, exe, source, env, cwd)
        result = probe(JOB, run, args.opencode, env, cwd, root, "raw-native-exe")
        if result["exit"] or not is_connected(result["stdout"]):
            raise RuntimeError("Native exe did not complete MCP connection; no deployment")
        if entry == 'device-access':
            try:
                run([str(args.opencode), 'mcp', 'add', '--global', 'windows-mcp', '--',
                     'remote-access', 'mcp', 'windows-mcp'], env, cwd)
                legacy = probe(JOB, run, args.opencode, env, cwd, root, 'B-legacy-alias-compatibility')
                assert is_connected(legacy['stdout']), legacy
                print('GREEN=B_LEGACY_ALIAS_TRUE_OPENCODE; compatibility config, not raw exporter', flush=True)
            finally:
                (config_dir / 'opencode.json').write_bytes(raw_config)
        for name in expected_entries:
            check_gateway_bytes(JOB, bin_dir / (name + '.exe'), env, cwd)
        methods = [json.loads(line)["method"] for line in Path(env["NATIVE_MCP_WIRE"]).read_text().splitlines()]
        assert "initialize" in methods and "tools/list" in methods, methods
        rows = [json.loads(line) for line in Path(env["NATIVE_MCP_LOG"]).read_text().splitlines()]
        starts = [r for r in rows if "pid" in r]
        exits = {r["exit"] for r in rows if "exit" in r}
        assert starts and all(r["argv"] == ["serve", "--transport", "stdio"] for r in starts), rows
        assert all(r["pid"] in exits for r in starts), "Backend did not close normally"
        print("GREEN=SHARED_INSTALLER_RAW_OPENCODE_INITIALIZE_TOOLS_LIST_EXIT; not desktop deployment")
    finally:
        JOB.close()


if __name__ == "__main__":
    main()
