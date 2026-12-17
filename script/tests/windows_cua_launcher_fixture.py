"""只在 Windows scratch 編譯真 launcher，以固定 adapter 啟動無功能子程序；不是 Driver 驗收。"""
import argparse
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

from windows_process_job import WindowsProcessJob

CONSUMER = "8f6dd8939bd5e1ade8bb9e3b5de7349501d8e989"

# python.exe 只在此 scratch 充當 uv stand-in；不下載依賴、不讀真入口或配置。
# .NET Absolute/GetFullPath 與 Python TEMP 可分別使用長路徑、8.3 短路徑；
# requirements 仍須為同一個 scratch 檔案，不因字串拼法不同而拒絕。
# Windows 的 execv 不保留原 process handle；stand-in 必須像 uv 一樣等 CLI，
# 否則 launcher 會在 adapter 尚未 ready 時清理尚存後代，測到錯誤拓撲。
UV = '''import os,subprocess,sys
assert sys.argv[1:6]==["--quiet","--no-project","--python",">=3.11","--with-requirements"],sys.argv[1:6]
assert os.path.samefile(sys.argv[6],os.environ["FIXTURE_REQUIREMENTS"]),(sys.argv[6],os.environ["FIXTURE_REQUIREMENTS"])
assert sys.argv[7:9]==["python","-B"],sys.argv[7:9]
sys.exit(subprocess.run([sys.executable,"-B",*sys.argv[9:]],check=False).returncode)
'''

ENTRY = '''import ctypes,importlib.util,json,os,sys
from pathlib import Path
from ctypes import wintypes as W
k=ctypes.WinDLL("kernel32",use_last_error=True)
k.OpenEventW.argtypes=[W.DWORD,W.BOOL,W.LPCWSTR];k.OpenEventW.restype=W.HANDLE
k.WaitForSingleObject.argtypes=[W.HANDLE,W.DWORD];k.WaitForSingleObject.restype=W.DWORD
k.SetEvent.argtypes=[W.HANDLE];k.SetEvent.restype=W.BOOL
k.CloseHandle.argtypes=[W.HANDLE];k.CloseHandle.restype=W.BOOL
if sys.argv[1:]==["daemon"]:
 h=k.OpenEventW(0x100000,False,os.environ["FIXTURE_STOP"])
 assert h
 try: assert k.WaitForSingleObject(h,60000)==0
 finally: k.CloseHandle(h)
 sys.exit(0)
assert sys.argv[1:] in (["up","cua","--local"],["ps","cua","--local"],["down","cua","--local"])
if sys.argv[1]=="up":
 spec=importlib.util.spec_from_file_location("fixed_cua_adapter",os.environ["FIXTURE_ADAPTER"])
 adapter=importlib.util.module_from_spec(spec);spec.loader.exec_module(adapter)
 owned=adapter.NativeWindows().launch([sys.executable,__file__,"daemon"])
 try:
  Path(os.environ["FIXTURE_READY"]).write_text(json.dumps({"pid":owned.pid}))
  assert sys.stdin.readline()=="commit\\n"
  owned.commit()
 except BaseException:
  if owned.job is not None: owned.rollback()
  raise
 print("fixture-up-committed",flush=True)
else:
 k.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];k.OpenProcess.restype=W.HANDLE
 h=k.OpenProcess(0x100000,False,int(os.environ["FIXTURE_PID"]))
 if sys.argv[1]=="down":
  stop=k.OpenEventW(2,False,os.environ["FIXTURE_STOP"])
  assert stop
  try: assert k.SetEvent(stop)
  finally: k.CloseHandle(stop)
 try:
  alive=bool(h) and k.WaitForSingleObject(h,0)==258
  if sys.argv[1]=="down" and h: assert k.WaitForSingleObject(h,10000)==0
  print(json.dumps({"alive":alive}))
 finally:
  if h: k.CloseHandle(h)
'''


def await_ready(path, process):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if path.exists():
            try:
                return json.loads(path.read_text())["pid"]
            except (ValueError, KeyError):
                pass  # 完整 JSON 才算 ready，不把檔案建立當作內容已寫完。
        if process.poll() is not None:
            # 只擷取 scratch fake entry 的 pipe，不輸出環境或其他程序資訊。
            # launcher 已退出仍可能有後代持 pipe，因此讀取也必須有期限。
            try:
                stdout, stderr = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                raise RuntimeError("Fixture early exit left inherited pipes open") from None
            print(json.dumps({"phase": "early-exit", "exit": process.returncode,
                              "stdout": stdout[-8192:], "stderr": stderr[-8192:]}), flush=True)
            raise RuntimeError("Fixture entry exited before suspended-launch ownership was recorded")
        time.sleep(0.02)
    raise TimeoutError("Fixture adapter did not launch its harmless child")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("Native Windows required; no skip or POSIX substitute")
    source = args.source.resolve()
    actual = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    if actual != CONSUMER:
        parser.error("Expected fixed agent-config " + CONSUMER + "; got " + actual)
    adapter = source / "skills/remote-access/scripts/remote_access_cua_windows.py"
    assert adapter.is_file()
    expected = subprocess.check_output(["git", "-C", str(source), "show",
                                        CONSUMER + ":skills/remote-access/scripts/remote_access_cua_windows.py"])
    assert adapter.read_bytes().replace(b"\r\n", b"\n") == expected, "Fixed adapter bytes differ"
    repo = Path(__file__).resolve().parents[2]
    csc = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    failures = []
    with tempfile.TemporaryDirectory(prefix="cua-launcher-") as directory:
        root = Path(directory)
        assert str(root).isascii(), "Use ASCII scratch; Unicode compiler support has its own gate"
        env = {key: value for key, value in os.environ.items()
               if key.upper() in {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATH"}}
        for key in ("TEMP", "TMP", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA"):
            env[key] = str(root)
        env.update(PYTHONNOUSERSITE="1", FIXTURE_ADAPTER=str(adapter))
        requirements = root / "skills/remote-access/scripts/requirements-mcp.txt"
        requirements.parent.mkdir(parents=True)
        requirements.write_text("", encoding="ascii")
        env["FIXTURE_REQUIREMENTS"] = str(requirements)
        (root / "run").write_text(UV, encoding="ascii")
        compiled = root / "launcher.exe"
        subprocess.run([str(csc), "/nologo", "/codepage:65001", "/target:exe",
                        "/reference:System.Web.Extensions.dll", "/out:" + str(compiled),
                        str(repo / "home/.chezmoitemplates/windows-device-launcher.cs")],
                       check=True, env=env, cwd=root, timeout=60)
        job = WindowsProcessJob()
        k = job.k
        from ctypes import wintypes as W
        k.CreateEventW.argtypes = [ctypes.c_void_p, W.BOOL, W.BOOL, W.LPCWSTR]
        k.CreateEventW.restype = W.HANDLE
        k.SetEvent.argtypes = [W.HANDLE]
        k.SetEvent.restype = W.BOOL
        try:
            for name in ("device-access", "remote-access"):
                # 只寫 scratch 的兩個 fake entry；固定 adapter checkout 完全只讀。
                entry = root / "skills" / name / "scripts" / name
                entry.parent.mkdir(parents=True, exist_ok=True)
                entry.write_text(ENTRY, encoding="ascii")
                exe = root / (name + ".exe")
                exe.write_bytes(compiled.read_bytes())
                exe.with_suffix(".json").write_text(json.dumps({"version": 1, "uv": sys.executable,
                                                              "source": str(root), "entry": name}))
                event = "Local\\cua-fixture-" + uuid.uuid4().hex
                stop = k.CreateEventW(None, True, False, event)
                assert stop
                ready = root / (name + "-ready.json")
                case_env = {**env, "FIXTURE_STOP": event, "FIXTURE_READY": str(ready)}
                proc = None
                held = None
                try:
                    proc = job.popen([str(exe), "up", "cua", "--local"], env=case_env, cwd=root,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, creationflags=0x08000000)
                    pid = await_ready(ready, proc)
                    # commit 之前取得精確 handle；不以事後同 PID 的程序判斷存活。
                    held = job.watch(pid)
                    stdout, stderr = proc.communicate("commit\n", timeout=30)
                    alive = k.WaitForSingleObject(held, 0) == 258
                    later_env = {**case_env, "FIXTURE_PID": str(pid)}
                    results = {}
                    for command in ("ps", "down"):
                        child = job.popen([str(exe), command, "cua", "--local"], env=later_env, cwd=root,
                                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE, text=True, creationflags=0x08000000)
                        out, err = child.communicate(timeout=30)
                        results[command] = {"exit": child.returncode, "stdout": out, "stderr": err}
                    stopped = k.WaitForSingleObject(held, 10000) == 0
                    row = {"entry": name, "consumer": actual, "up_exit": proc.returncode,
                           "up_stdout": stdout, "up_stderr": stderr,
                           "alive_after_up": alive, "stopped_after_down": stopped, **results}
                    print(json.dumps(row), flush=True)
                    if not (proc.returncode == 0 and alive and stdout == "fixture-up-committed\n"
                            and stderr == "" and results["ps"]["exit"] == 0
                            and json.loads(results["ps"]["stdout"])["alive"]
                            and results["ps"]["stderr"] == ""
                            and results["down"]["exit"] == 0
                            and results["down"]["stderr"] == "" and stopped):
                        failures.append(name)
                finally:
                    # 只通知自己持有的隨機 event；即使斷言失敗也不漏長命令。
                    k.SetEvent(stop)
                    if proc is not None:
                        if proc.poll() is None:
                            proc.kill()
                        proc.communicate(timeout=15)
                    if held:
                        job.wait_gone(held)
                    k.CloseHandle(stop)
        finally:
            job.terminate()
            job.close()
            print("FIXTURE_CLEANUP=owned_job_empty", flush=True)
    if failures:
        raise AssertionError("Local CUA fixture lost committed service: " + ", ".join(failures))


if __name__ == "__main__":
    main()
