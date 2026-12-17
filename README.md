# nezha-deploy

## 这是什么

给 Debian / Ubuntu 主机部署[哪吒监控](https://github.com/nezhahq/nezha)。Dashboard 使用官方 v2.12.1 镜像及内置前端、SQLite、历史存储和 MCP。节点使用官方 [Agent](https://github.com/nezhahq/agent) v2.5.2，由 systemd 管理。支持 Linux amd64 和 arm64。

**一行安装**。在对应机器的交互式 root Bash 终端执行，普通用户把 `| bash` 换成 `| sudo bash`。两端都需要 systemd、Python 3.9+、curl 和 CA 证书。请保留括号和 `pipefail`，让下载失败正确返回错误。入口会以 root 执行本仓库 `main` 的代码。

**主控机 · Dashboard**　先按 [ops 初始化指南](https://github.com/keepraw/ops#初始化服务器)准备 Docker Engine、Compose 插件和宿主 Caddy，另需 Git。域名 DNS 直指主控，80、443 可达，回环 8160 空闲。仅限首次安装，详见 [DEPLOY.md](DEPLOY.md#首次部署)。

```bash
(set -o pipefail; curl -qfsSL --proto '=https' https://raw.githubusercontent.com/keepraw/nezha-deploy/main/scripts/bootstrap.sh | bash -s -- dashboard)
```

输入小写完整域名和两次新密码。安装器在 `/opt/nezha-deploy` 启动面板，验证初始 admin 已改密后自动生成站点、校验并重载 Caddy。证书就绪后访问 `https://你的域名/dashboard`。

**被监控机 · Agent**　确认面板 HTTPS 正常，再在每台节点执行。安装需出站访问 GitHub 和面板 443，无需 Docker、Git 或 Caddy。

```bash
(set -o pipefail; curl -qfsSL --proto '=https' https://raw.githubusercontent.com/keepraw/nezha-deploy/main/scripts/bootstrap.sh | bash -s -- agent)
```

输入同一域名和面板“服务器 → 安装命令”中该用户的 32 位 `NZ_CLIENT_SECRET`。只在隐藏提示处粘贴密钥。默认使用已验证的 v2.5.2 和仅监控模式，版本更新及授权见[节点指南](docs/AGENT.md)。

**本项目的配置例外**：官方 Dashboard 会保存配置到 YAML，后续启动时其中的值可能覆盖环境变量。该例外仅适用于本项目，详见[合规清单](docs/COMPLIANCE.md)。

## 本地运行

在没有同名 Compose 项目和已发布站点的独立测试机上准备 Git、Python 3.9+、Docker Engine 和 Compose 插件，在仓库根目录运行以下命令。首次启动只绑定回环。

```bash
bash scripts/install.sh
docker compose ps
curl -fsS -H 'nz-realip: 127.0.0.1' http://127.0.0.1:8160/api/v1/setting
docker compose down
```

确认 JSON 中 `success` 为真。直连时浏览器缺少真实 IP 头，完整页面通过 Caddy 使用。再次启动用 `docker compose up -d`，不要重复初始化。停机不会删除 `data/`。

## 测试

```bash
for f in scripts/*.sh; do bash -n "$f" || exit 1; done
shellcheck scripts/*.sh
python3 -B tests/check.py
```

离线检查需要 Linux 伪终端、Bash、Compose 插件、Caddy、Python 3.9+、GNU tar 和 coreutils。它只在临时目录运行，不连接 Docker 守护进程。官方制品核验、断网联调和验证范围见[测试说明](docs/TESTING.md)。

## 配置

- [Dashboard 环境变量](.env.example)由初始化器写入本地 `.env`，不提交。公网域名同时用于 Caddy、面板和 Agent。新库默认启用 7 天内置 TSDB，禁止向有历史数据的旧库直接套用模板。
- [Agent 安装与权限](docs/AGENT.md)说明[节点环境变量](agent/.env.example)、默认监控模式和管理员授权流程。节点无需入站端口。
- [Telegram 和历史数据](docs/MONITORING.md)包含离线告警、恢复演练和历史查询。
- [OpenClaw](docs/OPENCLAW.md)说明如何按需连接官方原生 MCP。默认关闭。

## 部署

见 DEPLOY.md
