# OpenClaw 接入哪吒原生 MCP

仅供管理员按需操作。本项目不改本机 OpenClaw、Gateway、工具策略或凭据，不启动其它 MCP 服务。依据[哪吒 MCP 指南](https://nezha.wiki/guide/mcp.html)、[API Token 文档](https://nezha.wiki/guide/api.html)、OpenClaw 2026.12.11 的 [MCP 设置](https://docs.openclaw.ai/tools/mcp)、[传输](https://docs.openclaw.ai/cli/mcp/transports)和[注册表与审批](https://docs.openclaw.ai/cli/mcp/registry)。

## 从最小权限开始

1. 确认已授权使用面板持久化配置。Dashboard 默认关闭 MCP。管理员在“系统设置”中启用 MCP，保存后验证。只改已有部署的 `NZ_ENABLEMCP` 并不能可靠改变当前开关。后台保存会写入 `data/config.yaml`。
2. 在权限最小的独立用户下进入“系统设置 → API Tokens”，创建专用、短期 PAT。**填写明确的服务器 ID 白名单**。留空表示继承用户可操作的全部服务器。角色和所有权仍限制目标。空白名单不会拒绝所有节点。
3. 纯清单巡检只授 `nezha:inventory:read`。确需详情再加 `nezha:server:read`，优先限定到监控模式节点。PAT 只显示一次，存入受控密钥管理系统。不要与其他应用共用，不授 `nezha:*` 或管理通配权限。

| 官方工具 | 对应 PAT scope | 影响 |
| --- | --- | --- |
| `meta.whoami` | 任意有效 PAT | 返回用户、Token ID、权限和服务器范围 |
| `server.list` | `nezha:inventory:read` | 服务器清单和在线状态 |
| `server.get` | `nezha:server:read` | 指定节点的主机、状态和 GeoIP 快照 |
| `fs.list`、`fs.read`、`fs.download_url` | `nezha:server:read` | 目录、文件、临时下载链接 |
| `server.exec` | `nezha:server:exec` | 单次非交互命令 |
| `fs.write`、`fs.upload_url` | `nezha:server:write` | 写文件、临时上传链接 |
| `fs.delete` | `nezha:server:delete` | 删除文件或目录，须单独授权 |

**只读也可能读取敏感文件**。详情和文件读取共用 scope。PAT 同时可能访问同权限的 REST 接口。拥有执行权限的操作者还能通过命令间接读写文件。白名单限制目标服务器，无法指定文件路径、命令或审批人。监控模式由节点本地开关拒绝实际执行和文件操作；签发链接与 Agent 完成传输是不同阶段。临时 URL 也属于凭据，不要发到聊天或日志。

## 配置客户端

由管理员通过已有的安全机制将 `NEZHA_PAT` 注入 **Gateway 进程环境**。仅当前终端可见的变量不足以供运行中的 Gateway 使用。单独运行 CLI 探测时也要确保其配置解析环境可取得相同变量。禁止把 PAT 写进 Dashboard 的 `.env`、命令行、项目文件或请求 URL。

进入 OpenClaw 的 **Settings → MCP → Add server**，名称用 `nezha`，传输选 Streamable HTTP，URL 填 `https://nezha.example.com/mcp`，替换实际域名。使用该页配置编辑器合并下列 `mcp.servers.nezha` 对象，保留其他服务和原有安全策略。示例仅开放清单。

```json
{
  "url": "https://nezha.example.com/mcp",
  "transport": "streamable-http",
  "headers": {
    "Authorization": "Bearer ${NEZHA_PAT}"
  },
  "toolFilter": {
    "include": ["meta.whoami", "server.list"]
  }
}
```

保留变量引用，不要展开再粘贴。不要同时配 `auth: "oauth"`，该模式会忽略静态 Authorization。这里使用 PAT；网页登录 JWT、Agent 密钥均不可代用。OpenClaw 管理的注册表与 mcporter 分开，不需要运行 `openclaw mcp serve`。

## 发现和验证

```bash
openclaw mcp status --verbose
openclaw mcp doctor nezha --probe
openclaw mcp probe nezha
```

`status` 只说明本地定义。探测会真实连接。服务使用 `POST /mcp` 的 JSON-RPC 请求响应；`GET /mcp` 返回 405 属正常行为。先确认 `initialize` 和 `tools/list` 成功。v2.12.1 会列出注册的工具，**发现工具不表示授权成功**。还需核对当前会话的工具配置、过滤器和实际发现的名称。若有缓存，按现有 Gateway 重载策略刷新并在新会话检查。不要为使工具出现放宽全局策略。

先在私有会话请求“只调用 meta.whoami，核对身份、scopes 和 server_ids”，再请求“只调用 server.list，确认仅列出已授权的节点”。若白名单缺失或超出预期，立即停用令牌。需要详情时，在具备相应 scope 后把 `server.get` 加入 include，按发现的 schema 传 `server_id`。检查 JSON-RPC error 和 `result.isError`，HTTP 200 也可能是拒绝结果。

## 远程操作与撤销

- 运维与巡检使用不同 PAT、不同服务条目和明确的节点范围。主机管理员先按[节点授权步骤](AGENT.md#权限)短时解除 Agent 限制。只开放本次所需工具，操作前核对节点 ID、命令及参数或路径、变更内容、回退办法和有效期。写文件尽量使用 `if_match_sha256` 防止误覆盖。不要把密钥放入工具参数或读取凭据文件。
- **审批独立于权限**。哪吒的 PAT 和节点开关不提供逐次人工批准。OpenClaw 的工具过滤限制向模型暴露的工具。对使用 Codex 的运维条目，可由管理员执行 `openclaw mcp configure nezha-ops --approval prompt`，它设置 Codex 的 `defaultToolsApprovalMode`。`approve` 会免去逐次审批，`auto` 依赖工具标注。其他运行时需分别验证审批机制，不能假定默认会提示。先用测试节点验证拒绝审批确实不执行，无法保证时不要授予运维权限。
- 在 Dashboard 的 API Tokens 中吊销 PAT，验证旧凭据无法再次调用。紧急情况可关闭全局 MCP，但 PAT 其它 REST 权限仍需单独撤销。已完成的操作不会自动回滚。撤销临时授权后在目标节点恢复监控模式并重启。检查面板审计与实际文件或服务状态。
- 在 OpenClaw 中禁用或删除对应服务，或由管理员执行 `openclaw mcp unset nezha`。清除 Gateway 和探测客户端的旧凭据，按运行时要求刷新并确认工具退出。仅移除客户端配置不会吊销服务器 PAT。
