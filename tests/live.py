"""仅在断网、只有 lo 的一次性 Linux 测试机运行，不使用容器或系统服务。"""
import base64
import contextlib
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import dashboard, install_agent

IP = "127.0.0.1"
BACK, FRONT = 18008, 18160
ADDR = f"{IP}:{FRONT}"


@contextlib.contextmanager
def process(work, args, extra):
    env = dict(PATH="/usr/bin:/bin", HOME=str(work), **extra)
    proc = subprocess.Popen(args, env=env, cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        yield proc
    finally:
        proc.terminate()
        try:
            proc.wait(60)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise


def expect(ok, reason):
    if not ok:
        raise SystemExit(reason)


def wait_for(proc, check, reason, seconds=60):
    for _ in range(seconds):
        expect(proc.poll() is None, reason + "，子进程提前退出")
        try:
            if result := check():
                return result
        except (ConnectionError, http.client.HTTPException):
            pass
        time.sleep(1)
    raise SystemExit(reason + "，超时")


def api(path, body=None, token=None):
    return dashboard.request(path, body, token, port=FRONT)


def rpc(token, method, **params):
    conn = http.client.HTTPConnection(IP, FRONT, timeout=35)
    body = dict(jsonrpc="2.0", method=method, id=1, params=params)
    try:
        conn.request("POST", "/mcp", json.dumps(body),
                     {"Content-Type": "application/json", "Authorization": "Bearer " + token})
        result = json.load(conn.getresponse())
        expect("result" in result, "MCP 请求失败: " + method)
        return result["result"]
    finally:
        conn.close()


def call(token, name, denied="", **arguments):
    r = rpc(token, "tools/call", name=name, arguments=arguments)
    if denied:
        expect(r.get("isError") and denied in r["content"][0]["text"], "未按预期拒绝 " + name)
        return
    expect(not r.get("isError"), "工具调用失败: " + name)
    return r["structuredContent"]


def websocket(token):
    key = base64.b64encode(os.urandom(16)).decode()
    handshake = (f"GET /api/v1/ws/server HTTP/1.1\r\nHost: {ADDR}\r\nOrigin: http://{ADDR}\r\n"
                 f"Authorization: Bearer {token}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                 f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
    with socket.create_connection((IP, FRONT), timeout=10) as sock, sock.makefile("rb") as stream:
        sock.sendall(handshake.encode())
        expect(b" 101 " in stream.readline(), "WebSocket 握手失败")
        headers = http.client.parse_headers(stream)
        digest = hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
        expect(headers["Sec-WebSocket-Accept"] == base64.b64encode(digest).decode(), "WS accept 错误")
        opcode, length = stream.read(2)
        expect(opcode == 0x81 and (length & 0x80) == 0, "预期未掩码单帧文本")
        if length >= 126:
            length = int.from_bytes(stream.read(2 if length == 126 else 8), "big")
        expect(json.loads(stream.read(length)).get("servers"), "WebSocket 未返回节点")


def proxy_config(work):
    host = "nz.example.org"
    template = (ROOT / ".env.example").read_text().replace("nezha.example.com", host)
    template = template.replace("NZ_ENABLEMCP=false", "NZ_ENABLEMCP=true")
    template = template.replace("NZ_JWTSECRETKEY=\n", "NZ_JWTSECRETKEY=" + secrets.token_hex(32) + "\n")
    env = work / ".env"
    env.write_text(template)
    block = dashboard.site_config(env).replace(host + " {", f"http://{ADDR} {{\n\tbind {IP}")
    caddy = work / "Caddyfile"
    caddy.write_text("{\n admin off\n auto_https off\n servers {\n protocols h1 h2c\n }\n}\n" +
                     block.replace(":8160", f":{BACK}"))
    return caddy


def check_agent(work, binaries, jwt, client_secret):
    uid = str(uuid.uuid4())
    empty = work / "empty.yml"
    empty.write_text("{}\n")
    policy = dict(install_agent.POLICY, NZ_UUID=uid, NZ_SERVER=ADDR,
                  NZ_CLIENT_SECRET=client_secret, NZ_TLS="false")
    args = [binaries / "nezha-agent", "-c", empty]
    read = ["nezha:inventory:read", "nezha:server:read"]

    def pat(scopes, ids):
        return api("api-tokens", dict(name=secrets.token_hex(4), scopes=scopes, server_ids=ids,
                                      expires_in_days=1), jwt)["token"]

    inventory = pat(read, [])
    version = rpc(inventory, "initialize")["serverInfo"]["version"]
    expect(version.lstrip("v") == "2.12.1", "Dashboard 版本不符")
    names = {t["name"] for t in rpc(inventory, "tools/list")["tools"]}
    expect({"meta.whoami", "server.list", "server.get", "server.exec", "fs.read", "fs.write"} <= names,
           "MCP 工具不全")
    probe = work / "probe.txt"
    probe.write_text("sample")
    with process(work, args, policy) as agent:
        servers = wait_for(agent, lambda: call(inventory, "server.list", online_only=True)["servers"],
                           "Agent 未经 Caddy 上线")
        server, = servers
        sid = server["id"]
        expect(server["uuid"] == uid, "Agent 身份错误")
        ro = pat(read, [sid])
        expect(call(ro, "meta.whoami")["server_ids"] == [sid], "PAT 范围不符")
        call(ro, "server.get", server_id=sid)
        call(ro, "server.exec", "missing required scope", server_id=sid, cmd="/bin/true")
        websocket(ro)
        op = pat(read + ["nezha:server:exec", "nezha:server:write"], [sid])
        call(op, "server.exec", "disabled command", server_id=sid, cmd="/bin/true")
        call(op, "fs.read", "disabled file", server_id=sid, path=str(probe))
        call(op, "fs.write", "disabled file", server_id=sid, path=str(probe), content="changed")
        expect(probe.read_text() == "sample", "监控模式发生写入")
        metrics = f"server/{sid}/metrics?metric=cpu&period=1d"
        wait_for(agent, lambda: api(metrics, token=ro)["data_points"], "TSDB 无数据", 120)
        print("通过 HTTP、WebSocket、gRPC、MCP、PAT 权限、监控模式和 TSDB")
    policy["NZ_DISABLE_COMMAND_EXECUTE"] = "false"
    with process(work, args, policy) as agent:
        def ready():
            result = rpc(op, "tools/call", name="server.exec", arguments=dict(server_id=sid, cmd="/bin/true"))
            return not result.get("isError") and result["structuredContent"]["exit_code"] == 0
        wait_for(agent, ready, "显式运维模式未生效")
        call(op, "fs.read", server_id=sid, path=str(probe))
        call(op, "fs.write", server_id=sid, path=str(probe), content="changed", encoding="utf8")
        expect(probe.read_text() == "changed", "临时文件写入未生效")
        expect(call(inventory, "server.list")["count"] == 1, "UUID 重复注册")
        print("通过运维模式和重启身份检查")
    return metrics, ro


def run(work, binaries):
    caddy = proxy_config(work)
    (work / "data").mkdir()
    app = [binaries / "dashboard"]
    env = dict(line.split("=", 1) for line in (work / ".env").read_text().splitlines()
               if line and not line.startswith("#"))
    env.update(NZ_LISTENHOST=IP, NZ_LISTENPORT=str(BACK), NZ_SITENAME="first")
    with process(work, app, env) as dash:
        wait_for(dash, lambda: dashboard.request("setting", port=BACK), "Dashboard 初始化失败")
        with process(work, ["caddy", "run", "--config", caddy], {}) as proxy:
            wait_for(proxy, lambda: api("setting"), "Caddy 未就绪")
            password = secrets.token_urlsafe(24)
            jwt = dashboard.change_password(password, FRONT)
            profile = api("profile", token=jwt)
            expect(profile["login_ip"] == IP, "真实 IP 错误")
            metrics, ro = check_agent(work, binaries, jwt, profile["agent_secret"])
    restored = work / "restored"
    restored.mkdir()
    archive = work / "cold.tar.gz"
    subprocess.run(["tar", "-czf", archive, ".env", "data"], cwd=work, check=True)
    subprocess.run(["tar", "-xzkf", archive], cwd=restored, check=True)
    env = dict(line.split("=", 1) for line in (restored / ".env").read_text().splitlines()
               if line and not line.startswith("#"))
    env.update(NZ_LISTENHOST=IP, NZ_SITENAME="second", NZ_LISTENPORT="18009")
    with process(restored, app, env) as dash:
        settings = wait_for(dash, lambda: dashboard.request("setting", port=BACK), "恢复后旧端口不可用")
        expect(settings["config"]["site_name"] == "first", "YAML 优先级已变化")
        expect(dashboard.request(metrics, token=ro, port=BACK)["data_points"], "恢复后指标不可用")
        print("通过停机恢复、原 PAT、历史数据和 YAML 优先级检查")


if __name__ == "__main__":
    if len(sys.argv) != 2 or os.geteuid() == 0:
        raise SystemExit("请在无外网的一次性测试机以普通用户传入已验证的二进制目录。")
    devices = Path("/proc/net/dev").read_text().splitlines()[2:]
    expect([line.split(":")[0].strip() for line in devices] == ["lo"], "测试环境只能有 lo")
    with socket.socket() as sock:
        sock.bind((IP, 0))
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), Path(sys.argv[1]).resolve())
