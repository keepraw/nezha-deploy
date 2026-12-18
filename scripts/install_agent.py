#!/usr/bin/env python3
"""独立下载使用。只管理本脚本安装的 systemd Agent。"""
import argparse
import fcntl
import getpass
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import urllib.request
import uuid
import warnings
import zipfile

ROOT = Path("/opt/nezha-agent")
LEGACY = Path("/opt/nezha/agent")
SERVICE = Path("/etc/systemd/system/nezha-agent.service")
DEFAULT = "v2.5.2"
PIN = {
    "amd64": "a8a515911cdd7ac5ee17478bcb72532d5a77ad732755c7cf9dca590d1c4636bd",
    "arm64": "97774fb79288445e4d4b7d4ffd984b699df9c70ad4cb558710333a8b89be5096",
}
POLICY = {
    "NZ_TLS": "true", "NZ_INSECURE_TLS": "false", "NZ_DEBUG": "false",
    "NZ_DISABLE_AUTO_UPDATE": "true", "NZ_DISABLE_FORCE_UPDATE": "true",
    "NZ_DISABLE_COMMAND_EXECUTE": "true", "NZ_DISABLE_NAT": "true",
    "NZ_DISABLE_SEND_QUERY": "true",
}
UNIT = """[Unit]
Description=Nezha Agent (nezha-deploy)
After=network-online.target
Wants=network-online.target

[Service]
User=nezha-agent
DynamicUser=yes
WorkingDirectory=/opt/nezha-agent
Environment=NZ_DISABLE_COMMAND_EXECUTE=true NZ_DISABLE_AUTO_UPDATE=true NZ_DISABLE_FORCE_UPDATE=true NZ_DISABLE_NAT=true NZ_DISABLE_SEND_QUERY=true NZ_TLS=true
EnvironmentFile=/opt/nezha-agent/.env
ExecStart=/opt/nezha-agent/nezha-agent -c /opt/nezha-agent/data/empty.yml
Restart=always
RestartSec=10
UMask=0077
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
LimitCORE=0
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
"""


def fetch(url):
    with urllib.request.urlopen(url, timeout=60) as response:
        if not response.url.startswith("https://"):
            raise SystemExit("拒绝非 HTTPS 下载。")
        return response.read()


def download(version, arch):
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", version) or arch not in PIN:
        raise SystemExit("需要稳定版本 vX.Y.Z 和 amd64 或 arm64。")
    if tuple(map(int, version[1:].split("."))) < (2, 5, 1):
        raise SystemExit("本安装器仅支持已审计的安全开关基线 v2.5.1 及后续兼容版本。")
    release = json.loads(fetch("https://api.github.com/repos/nezhahq/agent/releases/tags/" + version))
    if release["tag_name"] != version or release["draft"] or release["prerelease"]:
        raise SystemExit("拒绝非稳定 Release。")
    base = "https://github.com/nezhahq/agent/releases/download/" + version + "/"
    filename = f"nezha-agent_linux_{arch}.zip"
    # 官方 workflow 用 awk 生成单空格分隔的两列。必须唯一、完整匹配文件名。
    rows = [line.split() for line in fetch(base + "checksums.txt").decode().splitlines()]
    sums = [row[0] for row in rows if len(row) == 2 and row[1] == filename]
    archive = fetch(base + filename)
    digest = hashlib.sha256(archive).hexdigest()
    api_sums = [a["digest"] for a in release["assets"] if a["name"] == filename]
    if sums != [digest] or api_sums != ["sha256:" + digest] or (version == DEFAULT and digest != PIN[arch]):
        raise SystemExit("官方 SHA256 校验失败，未安装。")
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        if z.namelist() != ["nezha-agent"]:
            raise SystemExit("Release 压缩包内容异常。")
        return z.read("nezha-agent")


def check_config(values):
    if set(values) != set(POLICY) | {"NZ_SERVER", "NZ_CLIENT_SECRET", "NZ_UUID"}:
        raise SystemExit("Agent 配置项不符，请人工核对。")
    for key, expected in POLICY.items():
        allowed = ("true", "false") if key == "NZ_DISABLE_COMMAND_EXECUTE" else (expected,)
        if values[key] not in allowed:
            raise SystemExit("Agent 安全设置不符，请人工核对。")
    if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}:443", values["NZ_SERVER"]):
        raise SystemExit("请使用小写完整域名和 :443。")
    if not re.fullmatch(r"[a-zA-Z0-9]{32}", values["NZ_CLIENT_SECRET"]):
        raise SystemExit("请核对用户的 Agent 连接密钥。")
    if str(uuid.UUID(values["NZ_UUID"])) != values["NZ_UUID"]:
        raise SystemExit("UUID 格式错误。")


def config(path):
    if path.exists():
        if not path.is_file() or path.stat().st_mode & 0o077:
            raise SystemExit("请先保护已有 .env，权限应为 0600。")
        pairs = [line.split("=", 1) for line in path.read_text().splitlines() if line and not line.startswith("#")]
        values = dict(pairs)
        if len(pairs) != len(values):
            raise SystemExit("Agent 配置存在重复项。")
        check_config(values)
        return
    warnings.simplefilter("error", getpass.GetPassWarning)
    values = dict(POLICY, NZ_SERVER=input("Dashboard 域名 (不含端口): ").strip() + ":443",
                  NZ_CLIENT_SECRET=getpass.getpass("Agent 连接密钥: "), NZ_UUID=str(uuid.uuid4()))
    check_config(values)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        for key, value in values.items():
            out.write(f"{key}={value}\n")


# DynamicUser previously derived this same name from the unit.
MANAGED_UNITS = (UNIT, UNIT.replace("User=nezha-agent\n", ""))


def check_service():
    # DynamicUser can reuse a pre-existing static account.
    for database in ("passwd", "group"):
        with open("/etc/" + database, encoding="utf-8") as entries:
            if any(row.startswith("nezha-agent:") for row in entries):
                raise SystemExit("静态账号或组与动态 Agent 身份同名，请先核对。")
    if LEGACY.exists() or LEGACY.is_symlink():
        raise SystemExit("发现旧版 Agent，请先人工迁移，保留 UUID。")
    # cat 失败也可能是无法联系 systemd。要求管理器明确给出单元状态。
    unit = subprocess.run(["systemctl", "show", "--all", "--no-pager",
                           "--property=LoadState,ActiveState,FragmentPath,DropInPaths", SERVICE.name],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, check=True)
    state = dict(line.split("=", 1) for line in unit.stdout.splitlines())
    if state.get("DropInPaths") != "":
        raise SystemExit("无法确认单元状态或存在额外的 systemd 配置，拒绝覆盖。")
    if SERVICE.exists():
        if (not SERVICE.is_file() or SERVICE.read_text() not in MANAGED_UNITS or state.get("LoadState") != "loaded"
                or state.get("FragmentPath") != str(SERVICE)):
            raise SystemExit("已有其他服务或安装不完整，拒绝覆盖。")
    elif (state.get("LoadState") != "not-found" or state.get("ActiveState") != "inactive"
          or state.get("FragmentPath") != ""):
        raise SystemExit("已有 systemd 服务或状态异常，拒绝覆盖。")


def install(version):
    arch = {"x86_64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine())
    binary = ROOT / "nezha-agent"
    env = ROOT / ".env"
    data = ROOT / "data"
    empty = data / "empty.yml"
    for path in (ROOT, binary, env, data, empty, SERVICE):
        if path.is_symlink() or (path.exists() and (path.stat().st_uid != os.geteuid() or path.stat().st_mode & 0o022)):
            raise SystemExit("目标路径不受 root 独占管理，请人工检查。")
    check_service()
    if SERVICE.exists():
        if not env.is_file() or not binary.is_file() or not empty.is_file():
            raise SystemExit("本项目安装不完整，拒绝覆盖。")
    elif ROOT.exists() and any(item != env for item in ROOT.iterdir()):
        raise SystemExit("发现已有 Agent，请先人工迁移，保留 UUID。")
    if empty.exists() and empty.read_bytes() != b"{}\n":
        raise SystemExit("检测到其他 YAML 配置，拒绝覆盖。")

    executable = download(version, arch)
    ROOT.mkdir(mode=0o755, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as work:
        target = Path(work) / "nezha-agent"
        target.write_bytes(executable)
        target.chmod(0o755)
        banner = subprocess.check_output([str(target), "--version"], text=True)
        if banner.split()[-1].lstrip("v") != version[1:]:
            raise SystemExit("Agent 自报版本与 Release 不符。")
        config(env)
        data.mkdir(mode=0o755, exist_ok=True)
        if not empty.exists():
            empty.write_bytes(b"{}\n")
            empty.chmod(0o444)
        target.replace(binary)
    if not SERVICE.exists():
        with SERVICE.open("x") as out:
            out.write(UNIT)
        SERVICE.chmod(0o644)
    for args in (["daemon-reload"], ["enable", SERVICE.name], ["restart", SERVICE.name],
                 ["is-active", "--quiet", SERVICE.name]):
        try:
            subprocess.run(["systemctl", *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (subprocess.CalledProcessError, OSError):
            raise SystemExit(f"systemctl {args[0]} 失败，已保留节点配置，请检查服务状态。") from None
    print(f"已启动 {version} linux/{arch}，请在 Dashboard 核实上线和身份。")


def maintain(action, version):
    if action == "install":
        install(version)
        return
    if SERVICE.is_symlink() or not SERVICE.is_file() or SERVICE.read_text() not in MANAGED_UNITS:
        raise SystemExit("未找到本项目安装的 systemd 服务，停止操作。")
    if action == "status":
        return subprocess.run(["systemctl", "is-active", SERVICE.name], check=False).returncode
    if action == "upgrade":
        install(version)
        return
    binary, empty = ROOT / "nezha-agent", ROOT / "data/empty.yml"
    for path in (ROOT, binary, empty.parent, empty):
        if path.is_symlink() or path.stat().st_uid != os.geteuid() or path.stat().st_mode & 0o022:
            raise SystemExit("安装路径不受 root 管理，停止卸载。")
    if empty.read_bytes() != b"{}\n" or list(empty.parent.iterdir()) != [empty]:
        raise SystemExit("Agent 数据目录包含其它配置，停止卸载。")
    subprocess.run(["systemctl", "disable", "--now", SERVICE.name], check=True)
    SERVICE.unlink()
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    binary.unlink()
    empty.unlink()
    empty.parent.rmdir()
    print("服务已卸载，节点身份保留在 /opt/nezha-agent/.env。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", default="install",
                        choices=("install", "upgrade", "status", "uninstall"))
    parser.add_argument("--version")
    args = parser.parse_args()
    if args.action == "upgrade" and not args.version:
        parser.error("upgrade 需要 --version vX.Y.Z")
    if os.geteuid() or not Path("/run/systemd/system").is_dir() or not Path("/etc/debian_version").exists():
        raise SystemExit("需要 Debian/Ubuntu、systemd 和 root。")
    os.umask(0o022)
    try:
        with open("/run/nezha-deploy-agent.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            sys.exit(maintain(args.action, args.version or DEFAULT))
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        raise SystemExit("终端输入中断或无法安全读取密钥。") from None
    except (OSError, ValueError, KeyError, IndexError, TypeError, http.client.HTTPException,
            zipfile.BadZipFile, subprocess.CalledProcessError):
        raise SystemExit("安装失败，请检查锁、官方 Release、配置与 systemd。") from None
