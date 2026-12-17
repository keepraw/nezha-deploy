# 哪吒监控

## 这是什么

适用于 Debian / Ubuntu。主控（Dashboard）显示监控数据，被控（Agent）负责上报。

**主控和被控都用 `root` 安装。** 如果用普通用户登录，先执行 `su -` 并输入 root 密码，装完用 `exit` 退出。

请先核对[安装条件](DEPLOY.md#首次部署)，确认信任本仓库 `main` 分支的脚本后再执行。

### 1. 在主控机上安装面板（只装一次）

- 安装 Git，按 [ops 指南](https://github.com/keepraw/ops#初始化服务器) 配好 Docker、Compose 和 Caddy。
- 将域名直接解析到主控机，确保 80、443 可访问，本机 8160 空闲。

```bash
(set -o pipefail; curl -qfsSL --proto '=https' https://raw.githubusercontent.com/keepraw/nezha-deploy/main/scripts/bootstrap.sh | bash -s -- dashboard)
```

按提示输入域名（如 `nezha.example.com`，不带 `https://`），再输入两次新密码（18–72 字节，建议用密码管理器生成 24 位随机字母和数字）。打开 `https://你的域名/dashboard`，用 `admin` 和新密码登录。

### 2. 在每台被控机上安装 Agent

在面板打开 **服务器 → 安装命令**，只复制 `NZ_CLIENT_SECRET` 的 32 位密钥。不要执行面板里的整条命令。

在被控机上执行以下命令，无需 Docker 或 Caddy。

```bash
(set -o pipefail; curl -qfsSL --proto '=https' https://raw.githubusercontent.com/keepraw/nezha-deploy/main/scripts/bootstrap.sh | bash -s -- agent)
```

输入主控域名，等提示“Agent 连接密钥”时再粘贴密钥。回到面板，确认这台服务器显示 **在线**。

<details>
<summary>本地运行、测试和配置（首次安装可跳过）</summary>

## 本地运行

在装有 Git、Python 3.9+、Docker 和 Compose 的独立空白测试机上，进入仓库根目录执行。面板只监听本机，以下命令检查接口后会停机并保留数据。

```bash
bash scripts/install.sh
docker compose ps
curl -fsS -H 'nz-realip: 127.0.0.1' http://127.0.0.1:8160/api/v1/setting
docker compose down
```

确认接口返回 `success: true`。再次启动用 `docker compose up -d`。

## 测试

在仓库根目录运行 `python3 -B tests/check.py`。依赖、脚本检查和隔离联调见[测试说明](docs/TESTING.md)。

## 配置

- [主控配置](.env.example)写在 `.env`。已有的 `data/config.yaml` 可能覆盖部分设置，详见[配置说明](docs/COMPLIANCE.md)。已有数据请按[升级步骤](DEPLOY.md#升级)操作。
- [被控配置](agent/.env.example)默认仅监控。Agent 由 systemd 以非特权用户运行，详见[节点权限](docs/AGENT.md)。
- [Telegram 告警和历史数据](docs/MONITORING.md) · [OpenClaw 接入](docs/OPENCLAW.md)

</details>

## 部署

见 [DEPLOY.md](DEPLOY.md)
