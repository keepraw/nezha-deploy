# AGENTS.md

<!-- ops:common:start 这一段从 keepraw/ops 的 AGENTS-common.md 原样复制，不要在项目里改 -->
## 通用规则

### 改动范围

- 只改任务涉及的内容，不做无关的重构、改名、文件移动或格式调整。
- 新增框架或依赖、更换构建工具或升级大版本前，说明要改什么、现有方案为什么不够用，并征得用户同意。
- 沿用仓库的目录结构、命名、错误处理和测试方式。
- 只针对实际可能出现的情况添加判断、兜底逻辑或重试。
- 不得删除或跳过已有测试。

### 配置和日志

- 项目参数从环境变量读取。本地开发使用 `.env`。新增配置项时，在 `.env.example` 中列出变量名并说明用途。外部工具自行维护的凭据留在其配置中。
- 仓库、日志和错误信息中不得包含密钥。
- 日志只写入标准输出，不写入文件。

### 测试

改动代码后，执行下方“本项目”中列出的测试命令。报告中只列实际运行过的测试结果，其余测试注明“未运行”。

### 部署

按 [keepraw/ops 部署规范](https://github.com/keepraw/ops/blob/main/DEPLOY-STANDARD.md) 执行。不得自行更改部署架构。已批准的例外只在本项目说明。

- 宿主环境由 ops 一次准备。80/443 归宿主 Caddy。项目只管理自己的站点，验证后重载。
- 管理和 Web 入口只绑定 `127.0.0.1`。沿用登记端口，有新监听时更新 [registry.md](https://github.com/keepraw/ops/blob/main/registry.md#端口登记)。
- 管理操作由 root 或已有权限的管理员执行，日常任务用普通账号。不要隐式提权、写死个人账号或给 AI 助手系统管理权限。
- 升级保留原账号、配置、数据和授权。敏感备份单独授权。运行版本可追溯，恢复使用备份对应的版本。

### 文档

- 用平实的中文写明命令和路径。部署变化同步更新 `DEPLOY.md` 的基本信息、首次部署、升级、备份、恢复、下线六节。
- 新项目 `README.md` 依次介绍这是什么、本地运行、测试、配置、部署。部署一节链接 `DEPLOY.md`，可附一键命令和必要前提。

### Git

- 每个任务使用一个分支，提交一个 PR。不得直接推送到主分支。
- 提交说明用一句话概括改动。
<!-- ops:common:end -->

## 本项目

### 项目简介

本项目只部署官方哪吒 Dashboard 和原生 Agent。面板由宿主机 Caddy 转发，节点默认仅监控。

### 技术栈

Docker Compose、宿主 Caddy、Bash、Python 3.9+ 标准库、systemd。SQLite 和 TSDB 均由官方 Dashboard 管理。

### 目录

| 路径 | 内容 |
| --- | --- |
| `compose.yaml`、`.env.example` | Dashboard 固定镜像与首装参数 |
| `agent/.env.example` | 原生 Agent 参数示例 |
| `scripts/` | 首装、站点生成、冷备和节点安装 |
| `tests/` | 离线检查、制品校验和隔离联调 |
| `docs/` | 合规差异、监控、节点授权、OpenClaw 和验证说明 |

### 命令

| 用途 | 命令 |
| --- | --- |
| 本地运行 | 在空白测试机执行 `bash scripts/install.sh`，详见 README |
| 测试 | `python3 -B tests/check.py`，不连接 Docker daemon |
| 脚本检查 | `for f in scripts/*.sh; do bash -n "$f" || exit 1; done` 和 `shellcheck scripts/*.sh` |
| 发行版联调 | 仅按 `docs/TESTING.md` 在一次性隔离环境运行 |

### 变更限制

- 不修改宿主主 Caddyfile，不加代理、数据库、前端或 MCP 服务。固定 8160，不接触生产 Docker socket 做验证。
- 不在命令、日志、测试输出、仓库和问题报告中透露凭据。禁止覆盖有效配置、UUID 或数据库。
- 升级核对官方稳定 tag、OCI 多架构索引、Agent 校验和、配置持久化和权限门控。监控模式不能靠客户端隐藏工具实现。
- 不通过脚本写回、删除或重建官方 YAML 规避配置冲突。OpenClaw 只提供文档。

### 项目约定

所有者已批准仅本项目例外：官方 Dashboard 可以生成和维护 `data/config.yaml` 及数据库内的应用设置，范围见 `docs/COMPLIANCE.md`。该例外不修改 ops，不适用于其他项目。未经授权不上线。
