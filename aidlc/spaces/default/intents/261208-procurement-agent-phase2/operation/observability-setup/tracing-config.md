# 轨迹配置：二期 AI 补货凑单助手

依据：需求 FR7.1–FR7.4；部署记录中的 `04-observability.sh`。

## 已开启

| 项 | 配置 | 核对（2026-12-09） |
|-|-|-|
| 轨迹目的地 | X-Ray → CloudWatch Logs（Transaction Search），日志资源策略 `qimu-transaction-search` 只允许 X-Ray 写入 `aws/spans` 和 `/aws/application-signals/data` | `aws xray get-trace-segment-destination`：CloudWatchLogs，ACTIVE |
| 索引比例 | X-Ray 索引规则 `Default` 1%（在免费额度内）；全部 span 仍写入 `aws/spans`，可以按 Trace 编号和会话编号查询 | 已设置 |
| Agent 侧采集 | AgentCore Runtime 自带的 AWS OpenTelemetry 发行版（`aws-opentelemetry-distro` 0.24.0），自动采集 HTTP 入口、Strands Agent、Bedrock 模型调用和 MCP 客户端 span，不用改代码 | 冒烟会话 `1b852904-…` 有完整的 span 链：`POST /invocations` → `invoke_agent` → `chat us.amazon.nova-2-lite-v1:0` → `execute_tool` → `mcp tools/call` |
| 会话关联 | 后端调用 AgentCore 时传入的 `runtimeSessionId` 与 Web 运行记录的会话编号相同，span 带 `session.id`，Runtime 日志流名为 `runtime-logs-<会话编号>` | 一致 |
| 后端运行记录 | 后端保存每轮的 `trace_id`、模型调用和工具调用（FR7.2），运行记录页按会话展示（FR7.3），草稿能跳到会话（FR7.4） | 冒烟会话的运行记录：模式 agentcore，提示词 v5，2 次工具调用 |
| 日志保留 | 本项目 3 个 Runtime 日志组保留 30 天；`/qimu/web` 30 天（NFR5） | 已设置 |

## 没有做的

- 后端（FastAPI）本身没有 X-Ray 或 OpenTelemetry 自动采集：后端到 AgentCore 的调用和 MCP 工具执行只记在后端运行记录里，以及 Agent 侧的 `mcp tools/call` 客户端 span 中。要把后端也接入同一条 Trace，需要在后端加 OpenTelemetry，属于代码改动，留到 v6 之后。
- 不开 AgentCore 在线评估（RESOURCES.md 记为 0 美元）；质量由离线评估和发布门禁衡量。

## 怎么查一个会话

1. 在 Web 运行记录页找到会话编号，或者用 `qimu-p2/04` 找最慢的一次调用。
2. CloudWatch → GenAI Observability → Bedrock AgentCore → Agent `QimuProcurementAgent_QimuProcurementAgent` → Sessions，搜索会话编号；也可以用 `qimu-p2/01` 填入会话编号。
3. Runtime 日志：日志组 `/aws/bedrock-agentcore/runtimes/QimuProcurementAgent_QimuProcurementAgent-hkm2ak5169-STAGING`，日志流 `runtime-logs-<会话编号>`。
