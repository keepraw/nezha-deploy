#!/usr/bin/env python3
"""首次初始化、在回环地址改默认密码、从 .env 生成宿主站点。"""
import getpass
import grp
import pwd
import http.client
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import warnings

ROOT = Path(__file__).resolve().parents[1]
SITE = Path("/etc/caddy/sites/nezha-deploy.caddy")
MAIN = Path("/etc/caddy/Caddyfile")
SITE_MARKER = "# Managed by nezha-deploy\n"
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"


def domain(value):
    if len(value) > 253 or not re.fullmatch(rf"(?:{LABEL}\.)+[a-z]{{2,63}}", value):
        raise SystemExit("请使用小写的完整域名，不带协议、端口或路径。")
    return value


def check_empty(root):
    env, data = root / ".env", root / "data"
    if env.exists() or env.is_symlink() or data.is_symlink() or (data.exists() and any(data.iterdir())):
        raise SystemExit("已有 .env 或数据，拒绝重新初始化。请按升级或恢复步骤处理。")


DASHBOARD_ID = 10816


def check_id():
    for lookup in (pwd.getpwuid, grp.getgrgid):
        try:
            lookup(DASHBOARD_ID)
        except KeyError:
            continue
        raise SystemExit("宿主已分配容器身份 10816，请先核对。")


def check_data(root):
    for path in (root / "data", root / "data/config.yaml", root / "data/sqlite.db"):
        info = path.lstat()
        if path.is_symlink() or (info.st_uid, info.st_gid) != (DASHBOARD_ID, DASHBOARD_ID):
            raise SystemExit("数据属主不符，旧 root 数据须先离线迁移。")
        if path != root / "data" and not path.is_file():
            raise SystemExit("配置和数据库须为普通文件。")


def init(root, host=None):
    check_empty(root)
    env, data = root / ".env", root / "data"
    host = domain(host if host is not None else input("Dashboard 域名: ").strip())
    template = (root / ".env.example").read_text()
    content = template.replace("nezha.example.com", host).replace(
        "NZ_JWTSECRETKEY=\n", f"NZ_JWTSECRETKEY={secrets.token_hex(32)}\n")
    data.mkdir(mode=0o700, exist_ok=True)
    check_id()
    data.chmod(0o700)
    os.chown(data, DASHBOARD_ID, DASHBOARD_ID)
    with env.open("x") as out:
        os.fchmod(out.fileno(), 0o600)
        out.write(content)


def site_config(env):
    settings = {}
    for line in env.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        if key in settings or not re.fullmatch(r"[A-Z][A-Z0-9_]*=[A-Za-z0-9_./:-]+", line):
            raise SystemExit("请检查 .env 格式和重复项。")
        settings[key] = value
    host = domain(settings.get("NZ_DASHBOARDHOST", ""))
    if not re.fullmatch(r"[0-9a-f]{64}", settings.get("NZ_JWTSECRETKEY", "")):
        raise SystemExit("请检查 JWT 配置。")
    if settings.get("NZ_INSTALLHOST") != host + ":443" or any(
        settings.get(k) != "nz-realip" for k in ("NZ_WEBREALIPHEADER", "NZ_AGENTREALIPHEADER")
    ):
        raise SystemExit("请核对 Agent 入口和两个真实 IP 请求头。")
    return f"""{SITE_MARKER}{host} {{
	@grpc path /proto.NezhaService/*
	reverse_proxy @grpc h2c://127.0.0.1:8160 {{
		header_up nz-realip {{remote_host}}
	}}
	reverse_proxy 127.0.0.1:8160 {{
		header_up nz-realip {{remote_host}}
	}}
	handle_errors {{
		respond "Proxy error" {{err.status_code}}
	}}
}}
"""


def check_site(first=False):
    if not MAIN.is_file() or MAIN.is_symlink() or not SITE.parent.is_dir() or SITE.parent.is_symlink():
        raise SystemExit("Caddy 主配置或站点目录异常，请先核对 ops 初始化。")
    lines = [s.strip() for s in MAIN.read_text().splitlines() if s.strip() and not s.lstrip().startswith("#")]
    if lines != ["import sites/*.caddy"]:
        raise SystemExit("Caddy 主配置不符合 ops 规范，拒绝修改站点。")
    if SITE.is_symlink() or (SITE.exists() and (first or not SITE.is_file())):
        raise SystemExit("站点路径异常或已有站点，拒绝覆盖。")
    previous = SITE.read_bytes() if SITE.exists() else None
    if previous is not None and not previous.startswith(SITE_MARKER.encode()):
        raise SystemExit("同名站点不由本项目管理，拒绝覆盖。")
    return previous


def check_caddy(host):
    check_site(first=True)
    try:
        subprocess.run(["systemctl", "is-active", "--quiet", "caddy"], check=True)
        routes = subprocess.check_output(["caddy", "adapt", "--config", str(MAIN)],
                                         stderr=subprocess.DEVNULL, text=True)
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit("请先按 ops 初始化并检查宿主 Caddy 服务和配置。") from None
    # 已有其他站点转发到 8160 时，启动新库会立即暴露默认账户。
    if re.search(r":8160\b", routes) or json.dumps(host) in routes.lower():
        raise SystemExit("已有 Caddy 路由使用该域名或 8160，请先人工核对。")


def publish(config, first=False):
    previous = check_site(first)
    validate = ["caddy", "validate", "--config", str(MAIN)]
    reload_caddy = ["systemctl", "reload", "caddy"]

    def run(command):
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def replace(content):
        with tempfile.NamedTemporaryFile(dir=SITE.parent, delete=False) as tmp:
            tmp.write(content)
        try:
            os.chmod(tmp.name, 0o644)
            if previous is None:
                os.link(tmp.name, SITE)  # 与其它站点部署并发时也不覆盖新文件。
            else:
                os.replace(tmp.name, SITE)
        finally:
            Path(tmp.name).unlink(missing_ok=True)

    replace(config.encode())
    reloading = False
    try:
        run(validate)
        reloading = True
        run(reload_caddy)
    except BaseException:
        if SITE.is_symlink() or not SITE.is_file() or SITE.read_bytes() != config.encode():
            raise SystemExit("站点文件已被外部更改，请人工核对并恢复运行配置。") from None
        if previous is None:
            SITE.unlink()
        else:
            replace(previous)
        if reloading:
            try:
                run(validate)
                run(reload_caddy)
            except (OSError, subprocess.CalledProcessError):
                print("原站点文件已恢复，但 Caddy 回退重载失败；请检查实际运行配置。", file=sys.stderr)
        raise


def request(path, body=None, token=None, port=8160):
    # 直接连接回环，不用系统 HTTP 代理，不跟随重定向，不打印响应或认证头。
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Content-Type": "application/json", "nz-realip": "127.0.0.1"}
    if isinstance(token, dict):  # JWT 登录返回的会话，非安全方法还需要双提交 CSRF。
        if body is not None:
            headers["Cookie"] = "nz-csrf=" + token["csrf"]
            headers["X-CSRF-Token"] = token["csrf"]
        token = token["token"]
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        conn.request("POST" if body is not None else "GET", "/api/v1/" + path,
                     json.dumps(body) if body is not None else None, headers)
        response = conn.getresponse()
        result = json.load(response)
        if response.status != 200 or not result.get("success"):
            raise SystemExit("Dashboard API 拒绝了请求，请检查初始化状态和凭据。")
        if path == "login":
            for raw in response.headers.get_all("Set-Cookie", []):
                cookie = SimpleCookie(raw)
                if "nz-csrf" in cookie and cookie["nz-csrf"].value:
                    return {"token": result["data"]["token"], "csrf": cookie["nz-csrf"].value}
            raise SystemExit("登录响应未提供 CSRF Cookie，停止操作。")
        return result.get("data")
    finally:
        conn.close()


def initial_admin(username, password, port):
    auth = request("login", {"username": username, "password": password}, port=port)
    profile = request("profile", token=auth, port=port)
    if profile.get("id") != 1 or profile.get("role") != 0:
        raise SystemExit("请使用新库的初始管理员账户。")
    return auth


def verify_admin(username, password, port=8160):
    if not password or password == "admin":
        raise SystemExit("拒绝使用空密码或默认密码发布。")
    return initial_admin(username, password, port)


def password_length_error(value):
    if not value:
        return "密码不能为空。"
    if len(value) < 11:
        return "密码太短，至少需要 11 个字符。"
    if len(value.encode("utf-8")) > 72:
        return "密码太长，最多允许 72 字节。"
    return None


def change_password(new, port=8160):
    if error := password_length_error(new):
        raise SystemExit(error)
    auth = initial_admin("admin", "admin", port)
    request("profile", {"original_password": "admin", "new_password": new}, auth, port)
    return verify_admin("admin", new, port)


def new_password():
    print("输入时屏幕不会显示密码。", file=sys.stderr)
    while True:
        new = getpass.getpass("为初始 admin 设置新密码 (至少 11 个字符，最多 72 字节): ")
        if error := password_length_error(new):
            print(error + "请重新输入。", file=sys.stderr)
            continue
        if new == getpass.getpass("再次输入: "):
            return new
        print("两次输入的密码不一致，请重新设置。", file=sys.stderr)


def password(new):
    for _ in range(60):
        try:
            request("setting")
            break
        except (OSError, http.client.HTTPException):
            time.sleep(1)
    else:
        raise SystemExit("回环地址上的 Dashboard 尚未就绪。")
    session = change_password(new)
    print("已验证初始管理员的新密码。", flush=True)
    return session


def site(session=None):
    first = session is not None
    if not all((ROOT / "data" / f).is_file() for f in ("config.yaml", "sqlite.db")):
        raise SystemExit("尚无 Dashboard 配置或数据库，拒绝发布。")
    config = site_config(ROOT / ".env")
    if not first:
        check_site()
        name = input("初始管理员用户名 [admin]: ").strip() or "admin"
        session = verify_admin(name, getpass.getpass("当前管理员密码: "))
    active = request("setting", token=session)["config"]
    host = config.splitlines()[1].split()[0]
    expected = {"dashboard_host": host, "install_host": host + ":443", "tls": True,
                "web_real_ip_header": "nz-realip", "agent_real_ip_header": "nz-realip"}
    if any(active.get(key) != value for key, value in expected.items()):
        raise SystemExit("面板有效域名、TLS 或 IP 头不符，请核对 .env 和现有 YAML。")
    if first and active.get("enable_mcp"):
        raise SystemExit("新库意外启用了 MCP，拒绝发布。")
    try:
        publish(config, first)
    except subprocess.CalledProcessError as exc:
        stage = "校验" if exc.cmd[0] == "caddy" else "重载"
        raise SystemExit(f"Caddy {stage}失败，已回退站点文件。请核对运行配置后再发布。") from None
    print(f"Caddy 已重载，请验证 https://{host}/dashboard 和证书。")


def check_docker():
    if os.getenv("DOCKER_HOST") or os.getenv("DOCKER_CONTEXT") or any(k.startswith("COMPOSE_") for k in os.environ):
        raise SystemExit("请取消远程 Docker 和 Compose 覆盖变量后再安装。")

    def docker(*args):
        return subprocess.check_output(["docker", *args], cwd=ROOT, stderr=subprocess.DEVNULL, text=True).strip()

    try:
        if docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}") != "unix:///var/run/docker.sock":
            raise SystemExit("请使用宿主机默认 Docker 套接字。")
        docker("compose", "version")
        if (docker("ps", "-aq", "--filter", "label=com.docker.compose.project=nezha-deploy")
                or docker("network", "ls", "-q", "--filter", "name=^nezha-deploy_default$")):
            raise SystemExit("已存在同名 Compose 容器或网络，拒绝首装。")
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit("请核对本机 Docker 和 Compose 插件。") from None


def check_port():
    try:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 8160))
    except OSError:
        raise SystemExit("本机 127.0.0.1:8160 不可用，拒绝首装。") from None


def compose(*args):
    try:
        subprocess.run(["docker", "compose", "-f", "compose.yaml", *args], cwd=ROOT, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit(f"Compose {args[0]} 失败，请在项目目录检查服务和镜像。") from None


def install(public):
    check_empty(ROOT)
    if SITE.exists() or SITE.is_symlink():
        raise SystemExit("请先核对现有站点，拒绝在已发布的入口下初始化。")
    check_docker()
    host = domain(input("Dashboard 域名: ").strip())
    if public:
        check_caddy(host)
    new = new_password()
    check_port()
    init(ROOT, host)
    compose("config", "--quiet")
    print("正在启动回环面板并修改初始密码…", flush=True)
    try:
        compose("up", "-d", "--no-recreate", "dashboard")
        session = password(new)
        check_data(ROOT)
    except BaseException:
        print("未确认改密成功，尝试停止本次面板，保留 .env 和数据。请按 DEPLOY.md 排查。", file=sys.stderr)
        compose("stop", "dashboard")
        raise
    if public:
        site(session)


def main(args):
    if os.geteuid() or ROOT != Path("/opt/nezha-deploy"):
        raise SystemExit("请用 root 在 /opt/nezha-deploy 执行 python3 -I scripts/dashboard.py 及对应子命令。")
    for path in (ROOT, ROOT / "scripts", Path(__file__), ROOT / "compose.yaml", ROOT / ".env.example", ROOT / ".env"):
        if path == ROOT / ".env" and not path.exists() and not path.is_symlink():
            continue
        info = path.lstat()
        if path.is_symlink() or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise SystemExit("管理文件必须由 root 独占管理，请核对目录和权限。")
    if args in (["site"], ["password"], ["check-data"]):
        check_id()
        check_data(ROOT)
        if args == ["check-data"]:
            return
    os.umask(0o077)
    warnings.simplefilter("error", getpass.GetPassWarning)
    if args in (["install"], ["install", "--publish"]):
        install("--publish" in args)
    elif args == ["init"]:
        init(ROOT)
    elif args == ["password"]:
        password(new_password())
    elif args == ["site"]:
        site()
    else:
        raise SystemExit("用法: python3 scripts/dashboard.py init|password|site|check-data|install [--publish]")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        raise SystemExit("终端输入中断或无法安全读取密码。") from None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException,
            subprocess.CalledProcessError):
        raise SystemExit("操作失败，请核对文件、回环 API 和 Caddy 状态，按 DEPLOY.md 排查。") from None
