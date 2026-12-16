"""原生 launcher 的 argv、透明 stdio、exit 與取消；只用自己複製的 fake entry。"""
import json
import os
import queue
import subprocess
import threading
from pathlib import Path


def check_launcher(job, run, exe, source, env, cwd):
    manifest = json.loads(exe.with_suffix('.json').read_text(encoding='utf-8'))
    entry = source / 'skills' / manifest['entry'] / 'scripts' / manifest['entry']
    requirements = source / 'skills/remote-access/scripts/requirements-mcp.txt'
    pins = dict(line.split('==', 1) for line in requirements.read_text(encoding='utf-8').splitlines() if line)
    original = entry.read_bytes()
    fake = '''import importlib.metadata, json, os, subprocess, sys, time
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
if sys.argv[1:]==["--fixture-cancel"]:
 child=subprocess.Popen([sys.executable,"-c","import time; time.sleep(120)"])
 print(json.dumps({"pid":os.getpid(),"uv":os.getppid(),"child":child.pid}),flush=True)
 time.sleep(120)
else:
 pins=json.loads(os.environ["ENTRY_FIXTURE_PINS"])
 print(json.dumps({"argv":sys.argv[1:],"orig":sys.orig_argv,"nobytecode":sys.dont_write_bytecode,
  "python":list(sys.version_info[:2]),"deps":{name:importlib.metadata.version(name) for name in pins}},ensure_ascii=False),flush=True)
 print("fixture-stderr",file=sys.stderr,flush=True)
 sys.exit(int(os.environ.get("ENTRY_FIXTURE_EXIT","0")))
'''
    args = ['', '空白 雪', 'a"b', 'x\\\\"y', 'trailing\\', '%PATH%', '!literal! &|<>^()', ' trailing space ']
    test_env = {**env, 'UV_OFFLINE': 'true', 'ENTRY_FIXTURE_PINS': json.dumps(pins)}
    try:
        entry.write_text(fake, encoding='utf-8')
        for code in (0, 37):
            result = run([str(exe), *args], {**test_env, 'ENTRY_FIXTURE_EXIT': str(code)}, cwd, check=False, creationflags=0x08000000)
            assert result['exit'] == code, result
            data = json.loads(result['stdout'])  # 只有一份 JSON，bootstrap stdout 雜訊會直接失敗。
            assert data['argv'] == args, data
            assert data['orig'][1:3] == ['-B', str(entry)], data
            assert data['nobytecode'] and data['python'] >= [3, 11], data
            assert data['deps'] == pins, data
            assert result['stderr'] == 'fixture-stderr\n', result
        # 一個 sibling control 不屬於 launcher 的內層 job，取消不能誤殺它。
        control = job.popen([os.sys.executable, '-c', 'import time; time.sleep(120)'], env=test_env,
                            cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        proc = job.popen([str(exe), '--fixture-cancel'], env=test_env, cwd=cwd, creationflags=0x08000000, stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8')
        handles = []
        try:
            ready = queue.Queue()
            def read():
                try: ready.put(json.loads(proc.stdout.readline()))
                except BaseException as error: ready.put(error)
            threading.Thread(target=read, daemon=True).start()
            ids = ready.get(timeout=30)
            if isinstance(ids, BaseException): raise ids
            handles = [job.watch(ids[k]) for k in ('uv', 'pid', 'child')]
            proc.kill()  # 只殺 launcher，不能靠測試的 outer job 一起殺才算成功。
            proc.wait(timeout=10)
            while handles:
                job.wait_gone(handles.pop())
            assert control.poll() is None, 'Cancellation killed unrelated sibling'
            print('GREEN=NATIVE_CANCEL_TREE_AND_SIBLING_ISOLATION', flush=True)
        finally:
            if proc.poll() is None: proc.kill()
            proc.communicate(timeout=10)
            while handles: job.wait_gone(handles.pop())
            if control.poll() is None: control.terminate()
            control.communicate(timeout=10)
        print('GREEN=NATIVE_ARGV_STDOUT_STDERR_EXIT0_EXIT37', flush=True)
    finally:
        entry.write_bytes(original)


def check_real_cli(run, exe, services, env, cwd):
    # 刻意 legacy codec；真 source 自己決定 UTF-8，不能以測試 PYTHONUTF8=1 遮罩。
    legacy = {**env, 'PYTHONIOENCODING': 'cp1252', 'PYTHONUTF8': '0'}
    for args in (['--help'], ['config', 'check', '--file', str(services)]):
        result = run([str(exe), *args], legacy, cwd, creationflags=0x08000000)
        assert result['stdout'] or result['stderr'], 'CLI unexpectedly empty'
    print('GREEN=REAL_SOURCE_CLI_WITH_LEGACY_PARENT_CODEC', flush=True)
