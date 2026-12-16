"""真 Skillshare／OpenCode 的隔離 Windows spawn 實驗，不部署日常配置。"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml


def run(argv, env, cwd, *, timeout=80, stdin=None, check=True):
    proc = subprocess.Popen(argv, env=env, cwd=cwd, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        stdout, stderr = proc.communicate(stdin, timeout=timeout)
    finally:
        if proc.poll() is None:
            subprocess.run([str(Path(env["SYSTEMROOT"]) / "System32/taskkill.exe"),
                            "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=15)
            proc.wait(timeout=15)
    result = {"argv": argv, "exit": proc.returncode, "stdout": stdout, "stderr": stderr}
    print(json.dumps(result, ensure_ascii=False), flush=True)
    if check and proc.returncode:
        raise RuntimeError(f"command exit={proc.returncode}")
    return result


def render(args, env, root, source, entry):
    values = {"uv": str(args.uv), "source": str(source), "entry": entry}
    data = " ".join(json.dumps(k) + " " + json.dumps(v) for k, v in values.items())
    expr = '{{ includeTemplate "windows-device-launcher" (dict ' + data + ') }}'
    config = root / "empty-chezmoi.toml"
    config.write_text("", encoding="utf-8")
    return run([str(args.chezmoi), "--no-tty", "--source", str(args.dotfiles),
                "--config", str(config), "--persistent-state", str(root / "chezmoi-state.boltdb"),
                "execute-template", expr], env, root)["stdout"]


def cleanup(root, env):
    # 只查本 fixture 唯一 TEMP marker，不讀服務配置；清除 standalone 的殘留也是失敗，不當成正常退出。
    script = r"""
$ErrorActionPreference='Stop'
$all=@(Get-CimInstance Win32_Process)
$keep=New-Object 'System.Collections.Generic.HashSet[int]'
[void]$keep.Add($PID)
$id=[int]$env:ENTRY_FIXTURE_PARENT
while ($id -gt 0 -and $keep.Add($id)) {
    $parent=$all | Where-Object ProcessId -eq $id | Select-Object -First 1
    if (-not $parent) { break }
    $id=[int]$parent.ParentProcessId
}
$rows=@($all | Where-Object { $_.CommandLine -and
    $_.CommandLine.Contains($env:ENTRY_FIXTURE_ROOT) -and -not $keep.Contains([int]$_.ProcessId) })
foreach ($row in $rows) {
    & "$env:SYSTEMROOT\System32\taskkill.exe" /PID $row.ProcessId /T /F 2>$null | Out-Null
}
ConvertTo-Json -Compress -InputObject @($rows | ForEach-Object { [int]$_.ProcessId })
"""
    result = subprocess.run([str(Path(env["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"),
                             "-NoProfile", "-NonInteractive", "-Command", script], env=env,
                            capture_output=True, text=True, encoding="utf-8", timeout=20, check=True)
    leftovers = json.loads(result.stdout.strip())
    if leftovers:
        raise RuntimeError(f"Orphan processes required forced cleanup: {leftovers}")


def main():
    parser = argparse.ArgumentParser()
    for key in ("source", "dotfiles", "root", "uv", "opencode", "skillshare", "chezmoi"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    assert os.name == "nt", "Native Windows only; no POSIX substitution"
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
        "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "UV_CACHE_DIR",
        "UV_PYTHON_INSTALL_DIR", "UV_TOOL_DIR", "UV_TOOL_BIN_DIR", "UV_NO_CONFIG", "UV_PYTHON_PREFERENCE",
        "UV_PYTHON_DOWNLOADS", "DOTFILES_SHA", "CONSUMER_SHA"}}
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1",
                "ENTRY_FIXTURE_ROOT": str(root), "ENTRY_FIXTURE_PARENT": str(os.getpid())})
    source = Path(env["APPDATA"]) / "skillshare"
    shutil.copytree(args.source / "skills/remote-access", source / "skills/remote-access")
    if (args.source / "skills/device-access").is_dir():
        shutil.copytree(args.source / "skills/device-access", source / "skills/device-access")
    config_dir = root / "opencode config 空白"
    config_dir.mkdir()
    env["OPENCODE_CONFIG_DIR"] = str(config_dir)
    bin_dir = root / "bin 空白"
    bin_dir.mkdir()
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
    (source / "config.yaml").write_text(yaml.safe_dump({"git_root": "root", "sources": {
        "skills": str(source / "skills"), "mcp": str(source / "mcp.yaml")},
        "targets": {}, "mcp": {"targets": ["opencode"]}}), encoding="utf-8")
    try:
        for tool, version in ((args.opencode, "2.5.1"), (args.skillshare, "0.38.6"), (args.uv, "0.13.16")):
            identity = run([str(tool), "--version"], env, cwd)
            assert version in identity["stdout"] + identity["stderr"], identity
        run([str(args.skillshare), "sync", "mcp", "-g"], env, cwd)
        generated = json.loads((config_dir / "opencode.json").read_text(encoding="utf-8"))
        mcp = generated["mcp"]
        row = mcp.get("servers", mcp)["windows-mcp"]
        assert row["command"] == [portable["command"], "mcp", "windows-mcp"], row
        print("GENERATED_ARGV=" + json.dumps(row["command"], ensure_ascii=False))
        # 先重現缺少入口；mcp list 的 exit 0 不代表 server connected。
        baseline = run([str(args.opencode), "--standalone", "mcp", "list"], env, cwd, check=False)
        assert "connected" not in baseline["stdout"].lower(), "Baseline unexpectedly connected"
        assert not Path(env["NATIVE_MCP_LOG"]).exists(), "Baseline launched backend"
        print("RED=MISSING_NATIVE_ENTRY")
        entry = portable["command"]
        launcher = bin_dir / (entry + ".cmd")
        launcher.write_text(render(args, env, root, source, entry), encoding="utf-8", newline="\r\n")
        result = run([str(args.opencode), "--standalone", "mcp", "list"], env, cwd, check=False)
        if result["exit"] or "windows-mcp" not in result["stdout"] or "connected" not in result["stdout"].lower():
            print("RED=CMD_NATIVE_SPAWN_NOT_PROVEN; no automatic fallback or deployment")
            raise RuntimeError("OpenCode .cmd candidate did not complete MCP connection")
        methods = [json.loads(line)["method"] for line in Path(env["NATIVE_MCP_WIRE"]).read_text().splitlines()]
        assert "initialize" in methods and "tools/list" in methods, methods
        rows = [json.loads(line) for line in Path(env["NATIVE_MCP_LOG"]).read_text().splitlines()]
        starts = [r for r in rows if "pid" in r]
        exits = {r["exit"] for r in rows if "exit" in r}
        assert starts and all(r["argv"] == ["serve", "--transport", "stdio"] for r in starts), rows
        assert all(r["pid"] in exits for r in starts), "Backend did not close normally"
        print("GREEN=OPENCODE_INITIALIZE_TOOLS_LIST_EXIT; prototype only, not deployment")
    finally:
        cleanup(root, env)


if __name__ == "__main__":
    main()
