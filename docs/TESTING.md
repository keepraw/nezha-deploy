# 验证方法和记录

## 离线检查

在仓库根目录执行，不需要管理员权限、运行中的 Docker、网络或任何真实凭据。

```bash
for f in scripts/*.sh; do bash -n "$f" || exit 1; done
shellcheck scripts/*.sh
python3 -B tests/check.py
```

`tests/check.py` 在临时目录使用随机测试值和不可用的 Docker socket 路径，运行真实 `docker compose config`、`caddy validate` 和 `caddy adapt`。覆盖回环端口、镜像格式、日志、挂载、默认网络、h2c 路由顺序和 IP 请求头。单独验证初始密码流程中的 CSRF 双提交、非默认管理员校验、拒绝重复初始化、站点回退、ZIP 校验和配置保留。下载、HTTP 响应、systemctl 和备份时的 Docker 停启使用替身。冷备测试用临时 SQLite 和模拟历史文件，执行真实压缩、比较、SHA256、解压和 SQLite 完整性检查。

同一命令还会运行 `tests/test_bootstrap.py`。它在临时目录里用伪终端和真实 Bash 管道执行文档中的安装命令，替换目标路径、root 检查、下载、服务命令和回环 API。测试检查密钥输入时终端已关闭回显、输出和命令参数不含测试凭据，覆盖无终端、下载失败、脚本截断、校验不符、改密失败、已有目录和服务、站点回滚、重复安装及显式升级。它不会访问宿主 Docker、Caddy 或 systemd 服务。

修改入口校验的文件时，在仓库根目录重新计算下列摘要，同步更新 `scripts/bootstrap.sh` 的对应行，再运行离线检查。入口与文件应一起发布，GitHub 缓存未同步时校验会失败，等版本一致再试，不要绕过校验。

```bash
sha256sum .env.example compose.yaml scripts/install.sh scripts/dashboard.py scripts/backup.sh
(cd scripts && sha256sum install_agent.py)
```

## 官方制品和隔离联调

仅限无生产数据、无其他服务的一次性 Linux 虚拟机，准备 Python 3.9+、Caddy、GNU tar、CA 证书和至少数 GiB 可用磁盘。普通用户操作。两个架构分别在对应机器上跑。联网准备阶段只下载制品，不执行下载的程序。

```bash
work=$(mktemp -d)
python3 -B tests/fetch.py "$work"
```

脚本通过 GHCR Registry API 取固定版本的 OCI 索引，比较原始内容摘要并检查 Linux amd64/arm64，再用固定 GitHub Release ZIP 摘要校验本机 Dashboard，调用项目的 Agent 下载校验逻辑。只在此步成功且目录由自己独占时继续。若临时目录禁止执行，改用支持执行的私有空目录。不要传入其他来源的文件。

通过虚拟机控制台断开并移除外部网卡，保持 `lo` 启用。同一普通用户在原终端运行以下命令。也可在支持用户与网络命名空间的测试环境中，仅在独立命名空间内启用 `lo`，再以普通用户运行。不要在远程生产宿主上更改网络或执行测试。

```bash
python3 -B tests/live.py "$work"
```

脚本要求仅有回环接口。使用全新临时库、随机身份及测试 PAT，只在 127.0.0.1 上使用测试端口 18008、18160 和重启对照端口 18009。运行官方发行二进制和临时 Caddy，关闭 Caddy 管理入口与自动 HTTPS。仅在该断网环境使用明文 h2c 到测试代理，生产 Agent 必须验证 TLS。测试启动和改密、WebSocket 101 与数据帧、Agent 经 gRPC 注册、MCP 发现和权限、监控模式拒绝执行和文件读写、显式运维模式执行 `/bin/true` 与读写测试文件、UUID 复用和 TSDB 数据点。停机归档，解压到不同目录，验证旧端口、站点名、PAT 及历史。结束后销毁测试机。

这不能代替正式镜像和 systemd 验收。在获准部署前，还需在专用测试主机用独立 Docker 和已授权域名按 DEPLOY 演练，检查真实证书链、服务重启、资源、Telegram 和回滚。不得连接生产 Docker 或导入真实告警、节点凭据做自动联调。

## 2026-12-16 证据

- [Dashboard v2.12.1](https://github.com/nezhahq/nezha/releases/tag/v2.12.1)（`7c97c3526e06da828837ec81884092b3ee8fa94e`）与 [Agent v2.5.2](https://github.com/nezhahq/agent/releases/tag/v2.5.2)（`705c1bbe9c22367cd4d03741fc4b53b286896a36`）由 GitHub 最新正式 Release 和 tag 核对。Agent v2.5.1 的核心源码与本次版本对照一致，另有工作流和依赖变化。
- [官方发布任务](https://github.com/nezhahq/nezha/actions/runs/49078467499/job/150969072509)成功，日志确认推送 `ghcr.io/nezhahq/nezha:v2.12.1`，索引 `sha256:61cef9a5fe0f70dac56c60e101c70ecfb64b2960213df4e08df83255755fcb1f`。构建平台为 linux/amd64、linux/arm64、linux/s390x。独立联网核验的 GHCR 索引与此相符。项目仅支持前两者。
- Agent 官方 Release API 中 amd64 ZIP 摘要为 `a8a515911cdd7ac5ee17478bcb72532d5a77ad732755c7cf9dca590d1c4636bd`，arm64 为 `97774fb79288445e4d4b7d4ffd984b699df9c70ad4cb558710333a8b89be5096`。官方校验清单为 [checksums.txt](https://github.com/nezhahq/agent/releases/download/v2.5.2/checksums.txt)。
- Bash 语法、ShellCheck 0.10.0、Compose v5.8.1 配置、Caddy 2.6.2 站点验证和 27 项离线测试均通过。
- `tests/fetch.py` 和 `tests/live.py` 已在 amd64 实际运行。使用官方发行包和仅回环的独立网络命名空间验证 Dashboard 启动、CSRF 改密、Caddy HTTP/WebSocket/gRPC 转发、MCP 只读和服务器范围、监控模式拒绝命令与文件操作、显式运维模式、UUID 保留、TSDB 写入与冷恢复。恢复后原 PAT 和历史可用，旧 YAML 仍优先。独立测试另确认 SQLite `integrity_check`、TLS 到 Caddy 再走 h2c、同源 WebSocket 101 和拒绝外站 Origin。Agent 的 TLS 测试仅对临时证书关闭校验，WebSocket 测试使用客户端临时信任，未验证生产证书。两种架构的官方 Agent ZIP 均校验通过。
- 本会话无 Docker 守护进程权限，未运行镜像内完整安装流程。systemd 实际安装、arm64 执行、Telegram 投递、OpenClaw Gateway 实连和 1 核 1 GB 负载测试未执行。未访问生产服务器。
