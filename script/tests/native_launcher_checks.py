"""原生 launcher 的 argv、透明 stdio、exit 與取消；只用自己複製的 fake entry。"""
import json
import os
import queue
import subprocess
import threading
import time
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
    if exe.stem == 'device-access':
        log = Path(env['NATIVE_MCP_LOG'])
        before = log.read_bytes() if log.exists() else None
        result = run([str(exe), 'devices'], legacy, cwd, creationflags=0x08000000)
        devices = json.loads(result['stdout'])
        assert devices['mapping'].startswith('未建立'), devices
        assert devices['local']['windows_session'] == 'not-probed', devices
        assert (log.read_bytes() if log.exists() else None) == before, 'devices started backend'
        print('GREEN=DEVICES_UTF8_JSON_NO_BACKEND', flush=True)
    print('GREEN=REAL_SOURCE_CLI_WITH_LEGACY_PARENT_CODEC', flush=True)


def check_gateway_bytes(job, exe, env, cwd):
    """額外逐 byte 稽核，不拿這個小client代替真OpenCode全鏈證據。"""
    proc = job.popen([str(exe), 'mcp', 'windows-mcp'], env=env, cwd=cwd,
                     creationflags=0x08000000, stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    incoming = queue.Queue()
    frames, errors = [], []
    def collect(stream, kind):
        for line in iter(stream.readline, b''):
            incoming.put((kind, line))
        incoming.put((kind, None))
    readers = [threading.Thread(target=collect, args=(stream, kind), daemon=True)
               for stream, kind in ((proc.stdout, 'stdout'), (proc.stderr, 'stderr'))]
    for reader in readers: reader.start()
    def consume(kind, line):
        if line is None: return None
        text = line.decode('utf-8', errors='strict')
        if kind == 'stderr':
            errors.append(text)
            return None
        frame = json.loads(text)
        assert frame.get('jsonrpc') == '2.0', frame
        frames.append(frame)
        return frame
    def send(value):
        proc.stdin.write((json.dumps(value, ensure_ascii=False) + '\n').encode('utf-8'))
        proc.stdin.flush()
    def response(number):
        deadline = time.monotonic() + 30
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0: raise TimeoutError('Gateway byte audit response deadline')
            kind, line = incoming.get(timeout=remaining)
            if kind == 'stdout' and line is None: raise AssertionError('Gateway stdout closed early')
            frame = consume(kind, line)
            if frame and frame.get('id') == number:
                assert 'result' in frame and 'error' not in frame, frame
                return frame['result']
    try:
        send({'jsonrpc':'2.0', 'id':1, 'method':'initialize', 'params': {
            'protocolVersion':'2025-06-18', 'capabilities':{},
            'clientInfo':{'name':'byte-audit-only', 'version':'1'}}})
        response(1)
        send({'jsonrpc':'2.0', 'method':'notifications/initialized'})
        send({'jsonrpc':'2.0', 'id':2, 'method':'tools/list', 'params':{}})
        tools = response(2)['tools']
        assert any(t['name'] == 'echo' for t in tools), tools
        proc.stdin.close()
        proc.wait(timeout=15)
        assert proc.returncode == 0, proc.returncode
        for reader in readers:
            reader.join(timeout=5)
            assert not reader.is_alive(), 'Gateway retained stdio after normal exit'
        while not incoming.empty(): consume(*incoming.get_nowait())
        assert {f.get('id') for f in frames} >= {1, 2}, frames
        print('GREEN=GATEWAY_BYTE_AUDIT_' + exe.stem + '; every stdout line UTF8 JSON-RPC; exit0', flush=True)
    finally:
        if proc.poll() is None: proc.kill()
        proc.wait(timeout=10)
        if not proc.stdin.closed: proc.stdin.close()
        for reader in readers: reader.join(timeout=5)
        proc.stdout.close()
        proc.stderr.close()
