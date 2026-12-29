"""以官方 --standalone 相同的 stdio lease 啟動真 server，按 MCP 事件等待，不輪詢設定。"""
import base64
import json
import queue
import secrets
import threading
import time
import urllib.request
from pathlib import Path


def probe(job, run, opencode, env, cwd, root, label):
    # ts_command.rs::standalone() = serve --stdio --port 0；stdin 是此 fixture 持有的 lease。
    lease_env = {**env, "OPENCODE_PASSWORD": secrets.token_hex(16)}
    errors = open(root / (label + "-server.stderr"), "wb")
    server = job.popen([str(opencode), "serve", "--stdio", "--port", "0"], env=lease_env,
                       cwd=cwd, stdin=-1, stdout=-1, stderr=errors, text=True, encoding="utf-8")
    response = None
    try:
        ready = queue.Queue()
        def read_ready():
            try:
                ready.put(json.loads(server.stdout.readline()))
            except BaseException as error:
                ready.put(error)
        threading.Thread(target=read_ready, daemon=True).start()
        value = ready.get(timeout=20)
        if isinstance(value, BaseException):
            raise value
        url = value["url"]
        assert url.startswith("http://127.0.0.1:"), "Fixture must use loopback only"
        token = base64.b64encode(("opencode:" + lease_env["OPENCODE_PASSWORD"]).encode()).decode()
        request = urllib.request.Request(url + "/api/event?types=mcp.status.changed",
                                         headers={"Authorization": "Basic " + token})
        response = urllib.request.urlopen(request, timeout=60)
        events = queue.Queue()
        def read_events():
            try:
                for line in response:
                    if line.startswith(b"data: "):
                        events.put(json.loads(line[6:]))
            except BaseException as error:
                events.put(error)
        threading.Thread(target=read_events, daemon=True).start()
        event = events.get(timeout=10)
        if isinstance(event, BaseException):
            raise event
        assert event["type"] == "server.connected", "Subscribe before starting location"
        # 證明 server 讀到相同隔離檔；先檢查路徑，不把未檢查的 config 內容寫入 log。
        loaded = run([str(opencode), "--server", url, "debug", "config"], lease_env, cwd, log=False)
        documents = [x for x in json.loads(loaded["stdout"]) if x["type"] == "document"]
        assert documents and all(Path(x["path"]).resolve().is_relative_to(root) for x in documents)
        assert any("windows-mcp" in x.get("info", {}).get("mcp", {}).get("servers", {}) for x in documents), \
            "Server did not normalize the actual Skillshare definition"
        print("LOADED_CONFIG=" + json.dumps([x["path"] for x in documents]), flush=True)
        # MCP.servers 是 registry 快照；初次 list 可早於 PluginSupervisor 非同步 activate。
        run([str(opencode), "--server", url, "mcp", "list"], lease_env, cwd, check=False)
        deadline = time.monotonic() + 60
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("MCP did not settle before fixture deadline")
            event = events.get(timeout=remaining)
            if isinstance(event, BaseException):
                raise event
            if event.get("type") != "mcp.status.changed" or event.get("data", {}).get("server") != "windows-mcp":
                continue
            assert Path(event["location"]["directory"]).resolve() == cwd.resolve()
            result = run([str(opencode), "--server", url, "mcp", "list"], lease_env, cwd, check=False)
            plain = result["stdout"]
            assert "windows-mcp" in plain, "Status event without a loaded server"
            print("MCP_STATUS_EVENT=" + json.dumps({"phase": label, "type": event["type"]}), flush=True)
            if any(status in plain for status in ("connected", "failed", "needs authentication", "closed")):
                return result
    finally:
        server.stdin.close()
        try:
            server.wait(timeout=15)
        finally:
            if server.poll() is None:
                job.terminate()
                server.wait(timeout=10)
            if response:
                response.close()
            server.stdout.close()
            errors.close()
