# 节点安装和授权

仅用于 Debian / Ubuntu、systemd、Bash、Python 3.9+、curl、CA 证书和 Linux amd64 / arm64。每台节点运行一个官方原生 Agent，主动连接 `域名:443`，验证证书。无需 Docker、反向代理、额外网络或入站端口。需能出站解析 DNS，访问 GitHub 发布资产及 Dashboard。上游还会查询公网 IP，不能把关闭任务探测理解为禁用所有对外请求。

## 安装

先在 Dashboard 确认 HTTPS 正常、系统设置中 Agent 对接地址正确且 TLS 打开。登录目标用户，进入“服务器 → 安装命令”，只在安全环境取出 `NZ_CLIENT_SECRET` 对应的 32 位值。它是**该用户的 Agent 连接密钥**。不能使用 PAT、JWT 或 YAML 的 `agent_secret_key`。不要运行复制出的整条命令，不要把密钥粘贴进 shell、聊天、脚本参数、日志或工单。清除剪贴板记录。

在每台节点的交互式 root Bash 终端执行这一行。普通账号先单独用 `su -` 切换，或使用管理员控制台。保留括号和 `pipefail`，以便报告下载失败。无需在节点安装 Git 或保存 GitHub 凭据。

```bash
(set -o pipefail; curl -qfsSL --proto '=https' https://raw.githubusercontent.com/keepraw/nezha-deploy/main/scripts/bootstrap.sh | bash -s -- agent)
```

这会以 root 执行公开分支上的入口，请先确认信任该来源。入口在临时目录下载并核对 `scripts/install_agent.py` 的 SHA256，只运行本项目安装器。按终端提示输入完整小写域名（不含协议、端口、路径）和密钥。密钥从 `/dev/tty` 无回显读取。不要开启命令跟踪。也可在已审阅的仓库副本中执行 `python3 -I scripts/install_agent.py install --version v2.5.2`。

默认固定在本项目已验证的 **v2.5.2**，不跟随最新 Release，尚未验证 v2.12.0 的兼容性。重复安装会按指定版本替换程序并重启服务，已有有效 `.env` 原样保留，包括 UUID、密钥和权限模式，不再提示输入。曾手动升级的节点请按下方升级步骤明确指定版本，避免退回默认版本。

安装器拒绝预发布、草稿及非 `vX.Y.Z` 版本。读取 [Release API](https://api.github.com/repos/nezhahq/agent/releases/tags/v2.5.2)，下载同版本的 `checksums.txt` 和 `nezha-agent_linux_amd64.zip` 或 `nezha-agent_linux_arm64.zip`。按[官方工作流](https://github.com/nezhahq/agent/blob/v2.5.2/.github/workflows/agent.yml)解析以空白分隔的哈希和文件名，要求文件名精确且唯一。校验 ZIP 的 SHA256、API 摘要及默认版本内置摘要后，只取 `nezha-agent`，检查自报版本再替换。摘要不能代替发布方签名。API 限流、网络或校验失败时不跳过验证。

- 二进制位于 `/opt/nezha-agent/nezha-agent`，身份和全部生效的项目参数在 root 专用的 `/opt/nezha-agent/.env`（0600），字段见[示例](../agent/.env.example)。
- 单元为 `/etc/systemd/system/nezha-agent.service`。systemd 用 `EnvironmentFile` 注入配置，命令行只传固定的 `-c /opt/nezha-agent/data/empty.yml`。该文件只有空映射 `{}`，root 持有，服务只读。Agent 先读 YAML 再读环境。安装器预生成随机 UUID，避免缺文件或 UUID 时触发上游保存含密钥的 YAML。不要删除或改写空映射。
- 使用 systemd 动态非特权账户 `User=nezha-agent`，旧单元由 DynamicUser 按同名服务推导，升级保留。用 `systemctl show nezha-agent -p User -p MainPID -p ActiveState` 核对。保留隔离措施、只读系统目录、独立临时目录和不可访问的家目录。部分进程、磁盘、连接和硬件指标可能受权限或挂载命名空间影响。与宿主实际数据比对，不能保证所有指标完整。不要为了补指标默认改成 root。
- 检出其它安装、单元不一致或缺少身份时停止。迁移已有官方安装需先停旧服务、备份原配置并人工审核路径与权限，不能让两个实例同时使用同一 UUID。安装器不导入或覆盖其它来源的配置。

```bash
systemctl is-active nezha-agent
journalctl -u nezha-agent -n 30 --no-pager
```

在面板确认出现新节点、上报时间持续更新并命名。进程为 active 不能证明 gRPC 已连通。掉线先查域名解析、主机时钟、TLS 证书链、443 的 HTTP/2、Caddy 到面板的 h2c、Agent 真实 IP 头和所属用户密钥。不要关闭证书验证来排障。

## 权限

默认监控模式使用 `NZ_DISABLE_COMMAND_EXECUTE=true`。在 v2.5.2 中它拒绝普通命令、终端、文件管理、MCP 命令、文件读写删除、文件流传输和远程读写配置。面板不能远程把这项改回去。上游源码及测试见[合规清单](COMPLIANCE.md)。两种模式均关闭自动和强制更新、NAT、任务式 HTTP/TCP/ICMP 探测。因此以本节点为探测端的服务监控不会工作，主机自身状态、离线和资源告警仍可用。

需要远程运维时，先限制面板账户和工具权限，核对[授权与审批](OPENCLAW.md)。**主机管理员**在目标机器执行以下命令，只将 `NZ_DISABLE_COMMAND_EXECUTE=true` 改为 `false`，保存再重启。

```bash
editor /opt/nezha-agent/.env
systemctl restart nezha-agent
systemctl is-active nezha-agent
```

这一个开关会同时开放命令、终端、文件和配置读取能力。上游没有独立的“只开终端”或“只准读某个目录”开关。操作以 Agent 的系统身份运行，写入仅限其可写路径，私有临时目录可能随重启消失。远程配置提交可能先得到接受应答，但只读空映射阻止后续持久化和热应用，不能指望通过面板转移身份或更新配置。直接在主机上维护 `.env`。

**已授权的命令或文件读取可能接触进程环境和 Agent 密钥**。不能将客户端工具过滤视为密钥隔离。仅对可信的操作者短时开放。结束后撤销运维 PAT，把该项改回 `true`，重启并验证拒绝。若密钥泄露，在面板轮换对应用户的连接凭据并同步更新受影响的所有节点，保留各自 UUID。

## 升级和回退

先将 `/opt/nezha-agent/.env` 及当前版本号加密备份到受控异机存储。在节点上显式指定已审核的稳定版本，下面以重装基线版本为例。也可在仓库目录运行 `python3 -I scripts/install_agent.py upgrade --version v2.5.2`。

```bash
(set -o pipefail; curl -qfsSL --proto '=https' https://raw.githubusercontent.com/keepraw/nezha-deploy/main/scripts/bootstrap.sh | bash -s -- agent upgrade --version v2.5.2)
```

现有有效配置按字节保留，包括 UUID、密钥和授权模式。重启会中断当前任务，先安排维护窗口。升级后检查服务和 Dashboard 节点 ID。

支持显式指定 v2.5.1、v2.5.2 和通过上述检查的后续兼容稳定版本。新版仍需先审阅安全开关、权限、校验格式并隔离实测。回退时用先前审阅的安装器和对应 `--version` 重装，不依赖 Agent 自更新。若单元有变化，先人工对比并在维护窗口迁移，不强制覆盖。安装失败时保留原身份文件，检查权限、版本及服务状态，避免重新注册。

同一节点换机时先停用旧实例。在没有其它 Agent 的新机执行下列命令，先还原身份，再运行上面的安装命令。将 `identity` 设为已解密的受控备份文件路径。安装器允许初始目录仅含经校验的 `.env`。严禁将同一身份克隆到多个在线节点。

```bash
install -d -m 755 /opt/nezha-agent
install -o root -g root -m 600 "$identity" /opt/nezha-agent/.env
```

## 卸载

使用已审阅的仓库副本执行以下命令。仅用一行安装的节点也可将上方安装命令的 `-- agent` 改成 `-- agent uninstall`，保留末尾括号。

```bash
python3 -I scripts/install_agent.py uninstall
```

卸载仅处理本项目单元和程序，保留 `/opt/nezha-agent/.env`。重新安装可使用同一个 UUID。按需在面板处理节点记录和授权。
