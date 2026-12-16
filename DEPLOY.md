# 部署

按 [keepraw/ops 部署规范](https://github.com/keepraw/ops/blob/main/DEPLOY-STANDARD.md)设计。第 5 节的配置来源要求有冲突，见下文及[合规清单](docs/COMPLIANCE.md)。未获例外授权前只做隔离验证。

## 基本信息

| 项目 | 配置 |
| --- | --- |
| 域名 | `.env` 的 `NZ_DASHBOARDHOST`，如 `nezha.example.com`，DNS 直连宿主 Caddy |
| 服务器 | 域名指向的 Debian / Ubuntu 主机，Linux amd64 或 arm64 |
| 目录 | `/opt/nezha-deploy` |
| 本机端口 | [已登记 8160–8169](https://github.com/keepraw/ops/blob/main/registry.md)，`127.0.0.1:8160` 映射容器 8008，8161–8169 预留 |
| 公网端口 | 仅宿主 Caddy 的 80、443。Web、WebSocket、MCP、gRPC 共用域名和 443。Agent 不开放入站 |
| 数据 | `/opt/nezha-deploy/data/` 挂载到 `/dashboard/data`。含 `config.yaml`、`sqlite.db` 及伴随文件、`tsdb/` 和上游其它状态。无具名卷 |
| 密钥 | Dashboard `.env` 中的 `NZ_JWTSECRETKEY`。上游在 YAML 和数据库中保存自己的密钥、账户、通知与授权数据。节点 `/opt/nezha-agent/.env` 含 `NZ_CLIENT_SECRET` 和唯一 `NZ_UUID` |
| 依赖的外部服务 | 首装/升级需 GitHub、GHCR。DNS 和证书签发由宿主处理。Agent 使用上游 DNS 与公网 IP 查询，Telegram 通知按需启用 |
| 入口 | 由 `scripts/dashboard.py site` 直接生成 `/etc/caddy/sites/nezha-deploy.caddy`。不修改主 Caddyfile，不保存站点副本 |

**配置决策**。Dashboard v2.12.1 先读 `NZ_*`，再合并 `data/config.yaml`。新库没有 `agent_secret_key` 时上游会生成并保存整份配置。后台更改、MCP 开关及保留策略也可能写回。重启时已有文件中的同名值可能优先，修改 `.env` 后重建仍不能保证生效。非空 `NZ_JWTSECRETKEY` 是明确的例外，最终优先且不随常规保存落盘，需自行轮换。**不能宣称完全符合 ops 的单一配置源要求。**

最小可行方案是由所有者批准此项目允许官方应用维护 YAML 和数据库内设置，部署参数、站点生成和 JWT 仍从 `.env` 获取，配置与状态一起备份。若不允许，等待上游提供环境优先且禁用配置持久化的官方模式，再验证发版。禁止启动时覆盖、定时同步、删除或只读挂载现有 YAML 来掩盖冲突。换域名要分别核对后台面板域名、Agent 对接地址、节点 `NZ_SERVER` 和 `.env`，重建容器并重新生成站点。不要仅改一处。

## 首次部署

等所有者批准配置例外、实现合入 `main` 后，从有私库读取权限的终端执行以下命令。待审版本的初始化和站点命令会退出，不应跳过它们直接启动 Compose。新 VPS 按 [ops 初始化指南](https://github.com/keepraw/ops#初始化服务器)安装 Docker 和宿主 Caddy。已有服务器先核对主配置导入 `sites/*.caddy`、站点目录存在、8160 空闲且没有同名项目或旧入口。准备 Git、Python 3.9+、curl、CA 证书。部署命令在受信任的 root 终端执行。

```bash
git clone https://github.com/keepraw/nezha-deploy.git /opt/nezha-deploy
cd /opt/nezha-deploy
bash scripts/install.sh
```

按提示输入完整小写域名，不含协议或路径。安装器只初始化空目录，生成权限 0600 的 `.env` 和 0700 的 `data/`，拉起官方固定镜像，通过回环 API 把初始 `admin` 账户的上游默认密码改为两次输入的新密码并重新登录验证。使用密码管理器保存 18–72 字节的随机密码。不要在多人不可信宿主上用默认账号启动。此时站点尚未发布。

若下载或改密中断，保持入口关闭，检查 `docker compose ps`，确认是本次新库后运行 `docker compose up -d`。仅在仍使用初始密码时运行 `python3 scripts/dashboard.py password`。若改密已经成功，请勿重置身份或删除数据。不要把 `docker compose config`、容器环境、生成的安装命令或错误截图发给他人。

确认改密成功、域名 A/AAAA 正确指向本机、443 支持 HTTP/2 后再发布。域名只用于示例，以下请求需换成实际域名。

```bash
docker compose ps
curl -fsS -H 'nz-realip: 127.0.0.1' http://127.0.0.1:8160/api/v1/setting
python3 scripts/dashboard.py site
curl -fsS https://nezha.example.com/api/v1/setting
```

站点命令需要再次输入初始管理员（ID 1）的当前用户名和非默认密码，恢复时也一样。它会验证身份并核对运行中面板的域名、TLS 和两个真实 IP 头。不要停用该账户的密码登录后直接依赖此流程。生成器先执行 `caddy validate --config /etc/caddy/Caddyfile`，通过后执行 `systemctl reload caddy`。失败时还原站点文件，检查运行中的配置后再试。Caddy 对 `/proto.NezhaService/*` 使用 h2c，其余走 HTTP 并自动处理 WebSocket。保留 Host、端口和 Origin，两个分支均以直连对端覆盖 `nz-realip`。不要在前面叠加 CDN，不开启访问日志、调试或请求头转储。回环端口只允许受信任的本机进程访问。

两次 API 均应返回 `success: true`，新库还应有 `data.tsdb_enabled: true`。访问 `https://nezha.example.com/dashboard`，核对系统设置里的两个真实 IP 头、Agent 对接地址为同域名加 `:443`、Agent TLS 已开、MCP 已关。核对在线用户 IP，浏览器网络面板应见 `/api/v1/ws/server` 返回 101 并连续收到数据帧。按[节点指南](docs/AGENT.md)安装官方 Agent。通过[告警和历史演练](docs/MONITORING.md)验收，有需要时再由管理员接入 [OpenClaw](docs/OPENCLAW.md)。

对于 1 核 1 GB，先试少量节点。Go 并行度 1，软目标 384 MiB，内置 TSDB 缓存预算 96 MB，保留 7 天。均非整机资源保证。用 `docker stats --no-stream`、`free -h`、`df -h data` 和 `du -sh data/*` 观察，留足系统及备份空间。日志用 `docker compose logs --tail 100 dashboard`，单文件 10m，最多 3 份。

## 升级

先完成并验证冷备，记录当前 `git rev-parse HEAD`。审阅目标 PR 的稳定版本、OCI 索引、变更说明和配置差异，按[测试说明](docs/TESTING.md)做恢复演练。新装模板会启用 TSDB，**上游启用时会删除旧 SQLite 的 `service_histories` 表且不自动迁移**。旧库保留原存储方式，不能直接替换 `.env`。若有格式迁移或历史损失风险，先停下决定。

```bash
cd /opt/nezha-deploy
git pull --ff-only
docker compose config --quiet
docker compose pull dashboard
docker compose up -d
docker compose ps
```

不重跑首装，不覆盖 `.env`、YAML、数据库或节点配置。仅修改 `.env` 时用 `docker compose up -d --force-recreate`，在后台核对实际值。若站点生成逻辑或域名改变，重复 `python3 scripts/dashboard.py site`。再次验收登录、节点、历史与告警。Agent 单独按[节点升级](docs/AGENT.md#升级和回退)操作。

回退需先关闭入口并停机，保存失败现场，使用升级前的代码和配套冷备，在空目录按恢复步骤重建。不要让旧镜像直接打开已迁移的新库。

## 备份

每天低峰期、每次升级和配置变更前执行。冷备会造成短时离线，提前安排维护窗口，避免告警误判。避免与升级、配置保存或其它备份并发。

```bash
cd /opt/nezha-deploy
bash scripts/backup.sh
docker compose ps
```

脚本停止正在运行的 Dashboard，打包 `.env` 和整个 `data/`，用 `tar -d` 与停机文件比较，再按原运行状态启动。产物在 `/var/backups/nezha-deploy/`，只接受成功生成且带同名 `.sha256` 的归档。失败时检查运行状态，必要时 `docker compose start dashboard`。空间不足时不要开始备份。站点和镜像不在包中。

将归档、校验文件和对应 Git 修订号加密保存到受控异机存储，保留至少一个升级前版本。节点身份需在各机器单独备份。每月和大版本变更前在不通外网的隔离机完整恢复副本，确认管理员登录、节点 ID、告警规则和历史曲线，禁止副本连接生产节点或发送通知。在新机使用同一备份路径并先设置 `archive` 为可信归档的绝对路径，校验和不能代替来源验证。

## 恢复

1. 在新服务器上运行 keepraw/ops 的 [`host/bootstrap.sh`](https://github.com/keepraw/ops/blob/main/host/bootstrap.sh)。
2. 执行 `git clone https://github.com/keepraw/nezha-deploy.git /opt/nezha-deploy`，进入 `/opt/nezha-deploy`，切换到备份对应的修订。
3. 在空数据目录下用 `sha256sum -c "$archive.sha256" && tar -xzkf "$archive"` 恢复 `.env` 和数据，核对权限与 `data/sqlite.db`。
4. 执行 `docker compose up -d` 启动服务。
5. 执行 `python3 scripts/dashboard.py site` 重新生成站点配置、校验并重新加载 Caddy。
6. 将域名的 DNS 记录指向新服务器。

## 下线

先撤销 PAT、移除客户端授权、停用告警并按节点指南停用 Agent。完成最后冷备后执行以下命令。

```bash
cd /opt/nezha-deploy
docker compose down
rm /etc/caddy/sites/nezha-deploy.caddy
caddy validate --config /etc/caddy/Caddyfile && systemctl reload caddy
```

删除对应 DNS 记录，由所有者更新 [ops 端口表](https://github.com/keepraw/ops/blob/main/registry.md)。保留数据、密钥和备份至确认不再需要后按保留策略销毁。
