# nezha-deploy

## 这是什么

给 Debian / Ubuntu 主机部署[哪吒监控](https://github.com/nezhahq/nezha)。Dashboard 使用官方 v2.12.1 镜像及内置前端、SQLite、历史存储和 MCP。节点使用官方 [Agent](https://github.com/nezhahq/agent) v2.5.2，由 systemd 管理。支持 Linux amd64 和 arm64。

**上线前待决定**：官方 Dashboard 会保存配置到 YAML，后续启动可能覆盖环境变量。严格要求所有配置只来自 `.env` 时，应暂停上线。详见[合规清单](docs/COMPLIANCE.md)。

## 本地运行

待审版本暂停 Dashboard 初装和站点发布。现在可按下节运行隔离测试。例外获批后，在没有同名 Compose 项目和已发布站点的独立测试机上准备 Git、Python 3.9+、Docker Engine 和 Compose 插件，再在仓库根目录运行以下命令。首次启动只绑定回环。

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

离线检查需要 Compose 插件、Caddy、Python 3.9+、GNU tar 和 coreutils。它只在临时目录运行，不连接 Docker 守护进程。官方制品核验、断网联调和验证范围见[测试说明](docs/TESTING.md)。

## 配置

- [Dashboard 环境变量](.env.example)由初始化器写入本地 `.env`，不提交。公网域名同时用于 Caddy、面板和 Agent。新库默认启用 7 天内置 TSDB，禁止向有历史数据的旧库直接套用模板。
- [Agent 安装与权限](docs/AGENT.md)说明[节点环境变量](agent/.env.example)、默认监控模式和管理员授权流程。节点无需入站端口。
- [Telegram 和历史数据](docs/MONITORING.md)包含离线告警、恢复演练和历史查询。
- [OpenClaw](docs/OPENCLAW.md)说明如何按需连接官方原生 MCP。默认关闭。

## 部署

见 DEPLOY.md
