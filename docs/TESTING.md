# 验证方法和记录

## 离线检查

在仓库根目录执行，不需要管理员权限、运行中的 Docker、网络或任何真实凭据。

```bash
for f in scripts/*.sh; do bash -n "$f" || exit 1; done
shellcheck scripts/*.sh
python3 -B tests/check.py
```

`tests/check.py` 在临时目录使用随机测试值和不可用的 Docker socket 路径，运行真实 `docker compose config`、`caddy validate` 和 `caddy adapt`。覆盖回环端口、镜像格式、日志、挂载、默认网络、h2c 路由顺序和 IP 请求头。单独验证初始密码流程中的 CSRF 双提交、非默认管理员校验、拒绝重复初始化、站点回退、ZIP 校验和配置保留。下载、HTTP 响应、systemctl 和备份时的 Docker 停启使用替身。冷备测试用临时 SQLite 和模拟历史文件，执行真实压缩、比较、SHA256、解压和 SQLite 完整性检查。

## 官方制品和隔离联调

仅限无生产数据、无其他服务的一次性 Linux 虚拟机，准备 Python 3.9+、Caddy、GNU tar、CA 证书和至少数 GiB 可用磁盘。普通用户操作。两个架构分别在对应机器上跑。联网准备阶段只下载制品，不执行下载的程序。

```bash
work=$(mktemp -d)
python3 -B tests/fetch.py "$work"
```

脚本通过 GHCR Registry API 取固定版本的 OCI 索引，比较原始内容摘要并检查 Linux amd64/arm64，再用固定 GitHub Release ZIP 摘要校验本机 Dashboard，调用项目的 Agent 下载校验逻辑。只在此步成功且目录由自己独占时继续。若临时目录禁止执行，改用支持执行的私有空目录。不要传入其他来源的文件。

通过虚拟机控制台断开并移除外部网卡，保持 `lo` 启用。同一普通用户在原终端运行以下命令。不要在远程生产宿主上更改网络或执行测试。

```bash
python3 -B tests/live.py "$work"
```

脚本要求仅有回环接口。使用全新临时库、随机身份及测试 PAT，只在 127.0.0.1 上使用测试端口 18008、18160 和重启对照端口 18009。运行官方发行二进制和临时 Caddy，关闭 Caddy 管理入口与自动 HTTPS。仅在该断网环境使用明文 h2c 到测试代理，生产 Agent 必须验证 TLS。测试启动和改密、WebSocket 101 与数据帧、Agent 经 gRPC 注册、MCP 发现和权限、监控模式拒绝执行和文件读写、显式运维模式执行 `/bin/true` 与读写测试文件、UUID 复用和 TSDB 数据点。停机归档，解压到不同目录，验证旧端口、站点名、PAT 及历史。结束后销毁测试机。

这不能代替正式镜像和 systemd 验收。在获准部署前，还需在专用测试主机用独立 Docker 和已授权域名按 DEPLOY 演练，检查真实证书链、服务重启、资源、Telegram 和回滚。不得连接生产 Docker 或导入真实告警、节点凭据做自动联调。

## 2026-12-16 证据

- [Dashboard v2.12.1](https://github.com/nezhahq/nezha/releases/tag/v2.12.1)（`7c97c3526e06da828837ec81884092b3ee8fa94e`）与 [Agent v2.5.2](https://github.com/nezhahq/agent/releases/tag/v2.5.2)（`705c1bbe9c22367cd4d03741fc4b53b286896a36`）由 GitHub 最新正式 Release 和 tag 核对。Agent v2.5.1 的核心源码与本次版本对照一致，另有工作流和依赖变化。
- [官方发布任务](https://github.com/nezhahq/nezha/actions/runs/49078467499/job/150969072509)成功，日志确认推送 `ghcr.io/nezhahq/nezha:v2.12.1`，索引 `sha256:61cef9a5fe0f70dac56c60e101c70ecfb64b2960213df4e08df83255755fcb1f`。构建平台为 linux/amd64、linux/arm64、linux/s390x。独立联网核验的 GHCR 索引与此相符。项目仅支持前两者。
- Agent 官方 Release API 中 amd64 ZIP 摘要为 `a8a515911cdd7ac5ee17478bcb72532d5a77ad732755c7cf9dca590d1c4636bd`，arm64 为 `97774fb79288445e4d4b7d4ffd984b699df9c70ad4cb558710333a8b89be5096`。官方校验清单为 [checksums.txt](https://github.com/nezhahq/agent/releases/download/v2.5.2/checksums.txt)。
- 本工作区已通过 Bash 语法检查、Compose v5.8.1 的配置解析、Caddy 2.6.2 的站点验证和 11 项离线测试。未安装 ShellCheck。systemd 校验在创建套接字时被拒绝（SO_PASSCRED）。联网准备阶段 DNS 不可用，联调在创建回环套接字时收到 EPERM。GitHub 只读接口可查源码、文档、Release 元数据和任务日志，不能代替二进制执行。
- 本次协作的独立测试记录（非本仓库脚本全链路）确认 amd64 Dashboard HTTP 200、YAML 覆盖环境、Agent ZIP 官方清单校验、直连与临时 Caddy TLS/HTTP2 到 h2c 注册。该次 Agent 测试仅对临时自签证书关闭验证，未验证生产 TLS。WebSocket 同源 101、拒绝跨站 Origin。只读 PAT 完成 initialize、tools/list（10 个工具）、meta.whoami 和 server.list，拒绝 server.exec。另发现裸 JWT 更新 profile 返回 CSRF 403，已据源码加入双提交并做响应替身回归。
- 未据此认定完整首装、systemd、正式镜像启动、arm64 执行、真实 TSDB 冷恢复、Telegram 投递、OpenClaw Gateway 实连或 1 核 1 GB 负载测试通过。
