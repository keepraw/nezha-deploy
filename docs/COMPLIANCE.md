# 合规清单与本项目例外

核对基线为 [keepraw/ops main bd81365](https://github.com/keepraw/ops/tree/bd8136500e1dbac52191a2a2f82df8655b1bd93e)。端口以线上登记表为准。这里的实现核对不代表生产环境验收，测试边界见[测试说明](TESTING.md)。

Dashboard 明确使用 10816:10816，直接启动官方程序，不运行覆盖 DNS 的包装脚本。项目特例仅限应用设置，不能据此允许 root 业务进程。下表测试说明仅对应原记录。

## 本项目已批准的特殊例外

**第 5 节单一配置源存在实际冲突。所有者已同意仅对此项目保留上游维护 YAML 的行为。**

- 例外仅覆盖官方 Dashboard 自己生成、读取和更新的 `data/config.yaml` 及数据库内应用设置（如通知和 PAT）。项目脚本不写该 YAML，部署输入、JWT 与站点生成仍取自 `.env`。管理员将两类文件一起备份，对照后台实际值处理漂移。该决定不修改 ops，也不适用于其他项目。
- 若必须严格只读环境，当前官方镜像无法满足。等待官方提供环境强制优先、配置和可写状态分离且不把部署字段写回配置的模式，再验证替换。改代码或维护定制镜像超出本项目范围。不能删除 YAML、定时覆盖、把生成文件当缓存丢弃或用只读挂载使后台保存失败。
- 被监控节点按需求运行原生 systemd 客户端，单独使用 `/opt/nezha-agent/.env` 和 `nezha-agent.service`，没有监听端口。若 ops 要把远端客户端也视为与 Dashboard 同名且同目录的服务，应明确该边界。项目不替用户更改 ops。

## 源码证据

1. [官方环境变量说明](https://nezha.wiki/configuration/environment.html)和 [Dashboard v2.12.1 model/config.go](https://github.com/nezhahq/nezha/blob/v2.12.1/model/config.go) 的 `Config.Read`、`koanfConf`、`mergeDedup`、`saveLocked` 显示，先读 `NZ_`，下划线转换为层次分隔符，例如 `NZ_INSTALLHOST`、`NZ_TSDB_DATAPATH`。再合并 YAML，顶层重复键会归一化，嵌套重复键不能假定环境优先。缺 `agent_secret_key` 时生成并保存当前配置，保存时还会显式持久化某些已关闭的环境设置。非空 `NZ_JWTSECRETKEY` 最后单独生效，正常保存省略它且跳过自动轮换。既有磁盘密钥不会因设置环境变量而立即被安全擦除。
2. [后台设置](https://github.com/nezhahq/nezha/blob/v2.12.1/cmd/dashboard/controller/setting.go)会保存运行态，包括 MCP 开关。独立官方 amd64 二进制试验中，空库首次使用环境指定站点名与监听端口，生成 YAML 和 SQLite。只改环境并重启后仍监听旧端口、保留旧站名。`env_file: .env` 只保证容器获注入。发布脚本另核对实际域名、TLS 及 IP 头，不做隐式修复。
3. [TSDB 初始化](https://github.com/nezhahq/nezha/blob/v2.12.1/service/singleton/tsdb.go)在成功打开存储后会删除旧 SQLite 服务历史表。只为新库提供启用模板。`init` 遇到非空数据目录或已有环境文件即退出。[官方 Dockerfile](https://github.com/nezhahq/nezha/blob/v2.12.1/Dockerfile)的工作目录是 `/dashboard`，数据卷是 `/dashboard/data`。[入口脚本](https://github.com/nezhahq/nezha/blob/v2.12.1/script/entrypoint.sh)会修改容器内的 DNS 配置，未改动宿主 DNS 或增加网络。
4. [Agent v2.5.2 model/config.go](https://github.com/nezhahq/agent/blob/v2.5.2/model/config.go)先读 YAML 后读环境，保留下划线。缺文件或 UUID 时会尝试保存含密钥的配置。因此服务使用预置的只读空映射和预生成的 `NZ_UUID`。有读取空 YAML 的动作，没有从中读取部署参数。普通远程编辑先通过门控，再由 [runtime_config.go](https://github.com/nezhahq/agent/blob/v2.5.2/cmd/agent/runtime_config.go) 先保存后发布。即使在运维模式也不提供远程持久化配置的保证。
5. [任务分派](https://github.com/nezhahq/agent/blob/v2.5.2/cmd/agent/task_dispatch.go)、[普通命令及配置下发](https://github.com/nezhahq/agent/blob/v2.5.2/cmd/agent/main.go)、[执行](https://github.com/nezhahq/agent/blob/v2.5.2/cmd/agent/mcp_exec.go)、[文件操作](https://github.com/nezhahq/agent/blob/v2.5.2/cmd/agent/mcp_handlers.go)、[大文件传输](https://github.com/nezhahq/agent/blob/v2.5.2/cmd/agent/mcp_fs_transfer.go)都使用真实的 `DisableCommandExecute` 检查。另见[终端与文件测试](https://github.com/nezhahq/agent/blob/v2.5.2/cmd/agent/disable_command_execute_gates_test.go)和[远程配置拒绝测试](https://github.com/nezhahq/agent/blob/v2.5.2/cmd/agent/apply_config_test.go)。自动和强制更新是两个独立开关，均已关。不能单独授权命令而禁止所有文件访问，具体风险见[节点权限](AGENT.md#权限)。
6. [官方脚本仓库](https://github.com/nezhahq/scripts/tree/14746e8987c5dc05e50b65d8565861ed0ba50f75)无正式 Release。审阅 main 的 `nezha/template.sh`、`extras` 和 `agent/install.sh`。其安装目录、端口、Compose 命名与配置处理不满足本任务，不调用交互安装器。参考[官方面板指南](https://nezha.wiki/guide/dashboard)、[Agent 指南](https://nezha.wiki/guide/agent)、[反代指南](https://nezha.wiki/guide/q3.html)、[MCP 指南](https://nezha.wiki/guide/mcp.html)，通过[官方文档源码](https://github.com/nezhahq/nezhahq.github.io/tree/f881c0cdd846ebb3617f239864255815b38aa009/docs)核对。

## 部署逐项核对

| ops 要求 | 本项目处理 | 结论 |
| --- | --- | --- |
| 1–2 入口、证书和站点 | 仅宿主 Caddy，按域名直接生成单站点，验证再重载。无主配置改动、证书、第二个代理或站点模板 | 本地验证生成结果 |
| 3 端口 | [线上登记表](https://github.com/keepraw/ops/blob/main/registry.md)核对 8160–8169，使用回环 8160，其余预留 | 已登记给 `nezha-deploy` |
| 4 目录、命名、镜像和网络 | `/opt/nezha-deploy`，Compose 首行名称，固定版本和索引，只有默认网络，无 host、socket、特权或自定义容器名 | Compose 解析已检查 |
| 5 配置 | 仅通过环境无法稳定控制上游配置，保留上游 YAML | **本项目已批准例外** |
| 5 数据和日志 | 仅挂载 `data/`。控制台日志轮转 10m × 3，unless-stopped。原生 Agent 用 journal | 已配置，实际容量未压测 |
| 6–7 文档和备份 | 固定章节和六步恢复。冷备环境及数据，无站点副本。Agent 身份分机保护 | 见测试范围 |
| 8–9 服务和变更 | 面板单容器，节点单独 systemd 出站，变更同步 DEPLOY 和端口登记 | 生产未验收 |
| 工程规则 | AGENTS 通用段保留标记且与线上原文一致，README 固定五章 | 已核对 |
