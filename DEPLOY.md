# 部署

按 [keepraw/ops 部署规范](https://github.com/keepraw/ops/blob/main/DEPLOY-STANDARD.md)设计。管理员已同意仅对本项目的上游 YAML 配置行为作例外，范围见下文及[合规清单](docs/COMPLIANCE.md)。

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

本项目允许官方应用维护 YAML 和数据库内设置，部署参数、站点生成和 JWT 仍从 `.env` 获取，配置与状态一起备份。该例外不修改 ops，也不适用于其他项目。禁止启动时覆盖、定时同步、删除或只读挂载现有 YAML。换域名要分别核对后台面板域名、Agent 对接地址、节点 `NZ_SERVER` 和 `.env`，重建容器并重新生成站点。不要仅改一处。

以下主控命令由 root 在 /opt/nezha-deploy 执行，首次克隆或管道安装在 /root，节点由各节点 root 在 /root 按节点指南操作。主控用 Compose 指定独立的 `10816:10816`，仅写 data。直接运行官方 /dashboard/app，保留 Docker DNS。要求默认 UID 映射且宿主没有占用该数字身份。节点使用动态非特权身份。没有 rclone 授权。

首次、升级和恢复均以 `docker compose top dashboard` 核对运行 UID/GID，用 `stat -c '%u:%g %a' data data/sqlite.db` 核对写入归属。镜像声明可用 `docker inspect --format '{{.Config.User}}' "$(docker compose ps -q dashboard)"` 查看，空值表示默认 root，须结合实际进程核对。身份异常时停止发布，先复核上游支持的运行方式。

## 首次部署

主控和节点分别执行下面对应的一行，无需 GitHub 登录。两端都需要 Debian / Ubuntu、systemd、Bash、Python 3.9+、curl 和 CA 证书。在受信任的交互式 root Bash 终端执行，普通账号先单独用 `su -` 切换，或使用管理员控制台。保留括号和 `pipefail`，让下载错误返回失败。管道只传代码，安装器通过 `/dev/tty` 交互。不要把凭据写入参数、环境命令或管道。

**主控机**先按 [ops 初始化指南](https://github.com/keepraw/ops#初始化服务器)准备 Docker Engine、Compose 插件和正在运行的宿主 Caddy，另需 Git。本项目不会运行 ops 初始化脚本。核对下列条件后再安装。

- `/etc/caddy/Caddyfile` 仅导入 `sites/*.caddy`，站点目录已存在，没有同名站点、域名冲突或指向 8160 的入口。确认磁盘配置与运行态一致。不要同时部署其他站点。
- 本机使用默认 Docker 套接字，8160 空闲，没有同名 Compose 项目，`/opt/nezha-deploy` 尚不存在。不要在有不可信本机用户的宿主启动默认账户。
- 域名 A/AAAA 直接指向本机，80 和 443 由 Caddy 使用，443 支持 HTTP/2。不要叠加 CDN。主控能访问 GitHub 和 GHCR。

```bash
(set -o pipefail; curl -qfsSL --proto '=https' https://raw.githubusercontent.com/keepraw/nezha-deploy/main/scripts/bootstrap.sh | bash -s -- dashboard)
```

该命令信任 GitHub HTTPS 和本项目 `main` 入口。在 `/opt` 的私有临时目录克隆 `main`，用 Git 检查对象，并比对入口内置的环境模板、Compose 和部署脚本 SHA256。一致后才移入 `/opt/nezha-deploy`，不覆盖已有目录。摘要用于防止版本混用，不能独立验证入口来源。也可审阅完整仓库后，在全新 `/opt/nezha-deploy` 内执行 `bash scripts/install.sh --publish`。

按提示输入完整小写域名，不含协议、端口或路径。输入两次新密码（至少 11 个字符，按 UTF-8 编码最多 72 字节）。输入时不回显。密码为空、太短、太长或两次不一致时，按提示重新设置密码，无需重填域名。

脚本生成 0600 的 `.env` 和 0700 的 `data/`，仅通过回环 API 验证初始 admin（ID 1、管理员角色），改密并重新登录。它随后核对运行中的域名、TLS、两个真实 IP 头和 MCP 关闭状态，自动生成站点，执行 `caddy validate --config /etc/caddy/Caddyfile` 和 `systemctl reload caddy`。正常安装无需再运行 `site`。Caddy 对 `/proto.NezhaService/*` 使用 h2c，其余走 HTTP 并自动处理 WebSocket。两条路径保留 Host、端口和 Origin，以直连对端覆盖 `nz-realip`。不要开启访问日志、调试或请求头转储。

**中断或失败时**先检查 `/opt/nezha-deploy` 和站点状态。不要删除配置、数据库或重置身份。不要向他人发送 `docker compose config`、容器环境、安装命令或错误截图。

- 目录尚未创建时，核对下载来源和网络后可重试。如果在输入域名或密码时退出，确认目录里只有本次下载的源码、尚无 `.env` 和数据后，用 root 执行 `cd /opt/nezha-deploy && bash scripts/install.sh --publish` 继续安装。
- 启动或改密验证失败会尝试停止本次面板。保持入口关闭，在项目目录检查 `docker compose ps -a`。确认是本次新库后用 `docker compose up -d` 启动。仅在仍使用上游默认密码时执行 `python3 scripts/dashboard.py password`。若改密已完成，请保留新密码。
- 已改密但未发布时保留回环面板。校验或重载失败会恢复原站点文件，若已尝试重载还会尝试重载原配置。检查 Caddy 运行态并排除问题后，在项目目录执行 `python3 scripts/dashboard.py site`。手动发布和恢复都须输入初始管理员的当前用户名及非默认密码，核对账户和实际配置。停用初始账户密码登录前要考虑这一要求。拒绝覆盖未受管的同名站点。

等待证书签发后在主控验收，将示例域名换成实际域名。

```bash
cd /opt/nezha-deploy
docker compose ps
curl -fsS -H 'nz-realip: 127.0.0.1' http://127.0.0.1:8160/api/v1/setting
curl -fsS https://nezha.example.com/api/v1/setting
```

两次 API 均应返回 `success: true`，新库还应有 `data.tsdb_enabled: true`。访问 `https://nezha.example.com/dashboard`，核对系统设置里的两个真实 IP 头、Agent 对接地址为同域名加 `:443`、Agent TLS 已开、MCP 已关。核对在线用户 IP，浏览器网络面板应见 `/api/v1/ws/server` 返回 101 并连续收到数据帧。

**被监控机**无需 Docker 或 Git，允许出站访问 GitHub 和面板 443。在节点上执行以下命令，输入同一域名和面板对应用户的 Agent 连接密钥。默认 v2.5.2，仅监控。身份与更新见[节点指南](docs/AGENT.md)。

```bash
(set -o pipefail; curl -qfsSL --proto '=https' https://raw.githubusercontent.com/keepraw/nezha-deploy/main/scripts/bootstrap.sh | bash -s -- agent)
```

通过[告警和历史演练](docs/MONITORING.md)验收，有需要时再由管理员接入 [OpenClaw](docs/OPENCLAW.md)。

对于 1 核 1 GB，先试少量节点。Go 并行度 1，软目标 384 MiB，内置 TSDB 缓存预算 96 MB，保留 7 天。均非整机资源保证。用 `docker stats --no-stream`、`free -h`、`df -h data` 和 `du -sh data/*` 观察，留足系统及备份空间。日志用 `docker compose logs --tail 100 dashboard`，单文件 10m，最多 3 份。

## 升级

**旧 root 面板不能直接升级。** 先用旧版停写、冷备并停止旧服务。在隔离主机用可信备份恢复到空目录，确认 data 内没有链接、特殊文件和独立挂载，核对 10816 未分配，仅对这个未启动的副本执行 `chown -R 10816:10816 data` 和 `chmod 700 data`。保留原配置、原库和节点 UUID，按恢复步骤验证后才能切换。失败时停止副本，恢复原版本和原始备份。

先完成并验证冷备，记录当前 `git rev-parse HEAD`。审阅目标 PR 的稳定版本、OCI 索引、变更说明和配置差异，按[测试说明](docs/TESTING.md)做恢复演练。新装模板会启用 TSDB，**上游启用时会删除旧 SQLite 的 `service_histories` 表且不自动迁移**。旧库保留原存储方式，不能直接替换 `.env`。若有格式迁移或历史损失风险，先停下决定。

```bash
cd /opt/nezha-deploy
git pull --ff-only
python3 -I scripts/dashboard.py check-data || exit 1
docker compose config --quiet
docker compose pull dashboard
docker compose up -d
docker compose ps
```

不重跑首装，不覆盖 `.env`、YAML、数据库或节点配置。仅修改 `.env` 时用 `docker compose up -d --force-recreate`，在后台核对实际值。若站点生成逻辑或域名改变，重复 `python3 scripts/dashboard.py site`。再次验收登录、节点、历史与告警。Agent 单独按[节点升级](docs/AGENT.md#升级和回退)操作。

回退需先关闭入口并停机，保存失败现场，使用升级前的代码和配套冷备，在空目录按恢复步骤重建。不要让旧镜像直接打开已迁移的新库。

## 备份

每日及变更前冷备。下列目录应使用受限加密存储，另存异机加密副本，解密授权单独保管。程序只做归档和校验。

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
4. 新版执行 `python3 -I scripts/dashboard.py check-data && docker compose up -d`，按基本信息核对身份，核对历史数据和告警设置。
5. 执行 `python3 scripts/dashboard.py site` 重新生成站点配置、校验并重新加载 Caddy。
6. 停旧实例后切换 DNS，验证 HTTPS 登录、节点上报和历史写入。失败时先停新实例，再恢复原服务和 DNS。

## 下线

先撤销 PAT、移除客户端授权、停用告警并按节点指南停用 Agent。完成最后冷备后执行以下命令。

```bash
cd /opt/nezha-deploy
docker compose down
rm /etc/caddy/sites/nezha-deploy.caddy
caddy validate --config /etc/caddy/Caddyfile && systemctl reload caddy
```

删除对应 DNS 记录，由所有者更新 [ops 端口表](https://github.com/keepraw/ops/blob/main/registry.md)。保留数据、密钥和备份至确认不再需要后按保留策略销毁。
