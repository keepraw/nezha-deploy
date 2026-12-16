# Telegram 告警和历史数据

## 从测试消息到离线恢复

只在管理员授权后接入 Telegram。需要 Dashboard 可出站访问 Telegram Bot API。面板本身宕机、DNS 或通知出口故障时，本机可能发不出离线告警。

1. 通过 Telegram 官方 @BotFather 的 `/newbot` 创建专用机器人，保存 Token。私聊先向机器人发送 `/start`，群聊则添加机器人、授予发送消息权限并向它发送命令。通过管理员已有的可信渠道获取目标 chat ID，群组 ID 可能是负数。不要把 Bot Token 交给查询 ID 的第三方。
2. 在后台“通知”中新建通知方式，取不含密钥的名称。按照[官方 Telegram 示例](https://nezha.wiki/guide/notifications.html)在私有表单填写以下内容。只在表单内替换尖括号部分，保留 `#NEZHA#`；开启 TLS 校验，不勾选跳过检查。

   | 字段 | 值 |
   | --- | --- |
   | URL | `https://api.telegram.org/bot<BOT_TOKEN>/sendMessage?chat_id=<CHAT_ID>&text=#NEZHA#` |
   | 请求方式 | GET |
   | 请求类型 | 默认 |
   | 请求头和请求体 | 留空 |

3. 保存会触发测试消息。确认目标聊天收到后，新建通知组并把该通知方式加入。若失败，检查机器人是否可发言、chat ID、TLS 和出口。通知 URL 本身含凭据，不要在浏览器地址栏、命令行或日志里测试，避免分享可能含 URL 的错误信息。数据库和备份按密钥保护，泄露后通过 BotFather 换 Token 并重测。
4. 在告警规则中新建“测试节点离线”，选该通知组，启用“仅一次”并开启规则，不关联任何任务。将下面的 `123` 换成测试服务器 ID。`cover: 1` 配合 `ignore` 表示只覆盖指定节点。

   ```json
   [{"type":"offline","duration":10,"cover":1,"ignore":{"123":true}}]
   ```

5. 在已授权测试节点执行 `sudo systemctl stop nezha-agent`，等待离线通知，再执行 `sudo systemctl start nezha-agent`，确认面板同一节点恢复上报并收到恢复通知。即使没有收到故障通知也要及时重新启动 Agent。故障/恢复各通知一次，失败可能重试。`duration` 至少 3，窗口约为其值乘 3 秒，另有离线判定、检查和网络延迟。
6. 验证后按实际 ID 扩大范围。CPU 高负载可另建一条规则，例如 `[{"type":"cpu","min":0,"max":90,"duration":20}]`。普通阈值需有足够新样本且窗口内超过 70% 的时间越界。离线时资源值可能未知，不能与离线条件合并要求同时满足。

## 查看历史

| 需要回答的问题 | 在哪里看 | 保存方式 |
| --- | --- | --- |
| 当前 CPU、内存、网速怎样 | 服务器列表或详情的实时状态 | Agent 持续上报，浏览器通过 WebSocket 更新 |
| 昨天 CPU 是否打满 | 服务器详情的历史曲线，选 1 天或 7 天，切换指标 | 本项目新库启用官方内置 TSDB，路径 `data/tsdb`，目标保留 7 天 |
| 何时上线、持续多久 | 服务器在线历史和在线率 | SQLite 会话记录，系统设置中的在线统计范围默认 7 天，独立于 TSDB |
| 某服务请求是否成功 | 服务监控详情 | 仅适用于实际执行的探测。本项目 Agent 默认拒绝下发探测。启用 TSDB 后由 TSDB 保存，未启用时可用 SQLite |

登录后台，用浏览器网络面板检查 `GET /api/v1/setting` 的 `data.tsdb_enabled`。等节点连续上报并完成刷盘后，同源打开下列地址，将 `123` 替换为真实数字 ID。使用已有登录会话，无需复制 Token。

- `/api/v1/server/123/metrics?metric=cpu&period=1d` 应有 `data.data_points`，包含 `ts` 和 `value`。还可查 `memory`、`disk` 或 `net_in_speed`。空数组并不一定是零负载。
- `/api/v1/server/123/online-history?days=7` 检查每日在线时长、在线率及时间段。请求天数受后台统计范围限制。
- 备份恢复后对比同一节点 ID 在恢复前已有的时间点。没有采集的数据不能补算。

## 容量和迁移

[官方 TSDB](https://nezha.wiki/guide/q15.html) 在 `tsdb.data_path` 为空时关闭。这是 Dashboard 内置存储，不增加数据库容器。低于保留空间阈值（示例 1 GiB）会丢弃新写入；真正写满或超配额可能要在腾出空间后重启。检查 `df -h data`、`du -sh data/tsdb` 和 `docker compose logs --tail 100 dashboard` 中的 TSDB 初始化、停写或恢复提示。启用成功也不能保证所有采样点都持久化。

**已有 SQLite 服务历史时禁止直接开启 TSDB**。上游成功初始化后会删除旧 `service_histories` 表，不迁移旧记录。先冷备并在隔离副本核实取舍。关闭 TSDB 也不会把历史迁回 SQLite。已有库保留策略要以生效的 YAML 和运行状态为准，参见[部署说明](../DEPLOY.md)。
