# Logs Insights 保存查询：二期 AI 补货凑单助手

位置：CloudWatch → Logs Insights → Saved queries，前缀 `qimu-p2/`。定义在 `monitoring-stack.yaml`（`AWS::Logs::QueryDefinition`）。

span 的属性名带点号（例如 `attributes.session.id`），查询里必须用反引号括起来。第一次部署时没有加反引号，查询能跑但结果为空，11:37 改正。02、03、04 已在 `aws/spans` 上实际执行并返回了结果。

| 名称 | 日志组 | 用途 | 对应「单 Session / 单工具调用 / 长程任务」 | 验证（11:36） |
|-|-|-|-|-|
| `qimu-p2/01-单个会话完整轨迹` | `aws/spans` | 把查询里的「替换为会话编号」换成会话编号（运行记录页或 `qimu-p2/04` 能看到），按时间列出该会话的全部 span：HTTP 入口、Agent 循环、模型调用（带令牌）、MCP 工具调用 | 单 Session | 结构同 02、04，未单独执行 |
| `qimu-p2/02-工具调用次数和耗时` | `aws/spans` | 每个工具的调用次数、成功或失败、平均和 P95 耗时 | 单工具调用 | `replenishment_overview` 成功 5 次，平均 45 毫秒，P95 59 毫秒 |
| `qimu-p2/03-每个会话的模型调用和令牌` | `aws/spans` | 每个会话的模型调用次数、输入和输出令牌、模型耗时 | 成本 | 5 个会话；最多的一个 3 次模型调用、17,669 输入令牌、694 输出令牌 |
| `qimu-p2/04-最慢的 Agent 调用（长程任务）` | `aws/spans` | 按耗时倒序列出 Agent 调用，带会话编号和 Trace 编号 | 长程任务 | 6 条，最慢的一次 4.3 秒 |
| `qimu-p2/05-后端异常和 Agent 调用失败` | `/qimu/web` | 后端日志中的 Traceback、Exception、ERROR、`agent_invoke_failed` | 错误 | 部署后没有匹配的日志 |
| `qimu-p2/06-Agent Runtime 错误日志` | `/aws/bedrock-agentcore/runtimes/QimuProcurementAgent_QimuProcurementAgent-hkm2ak5169-STAGING` | Runtime 日志里的 error、exception、timeout | 错误 | 部署后没有匹配的日志 |

## span 名称（由 AgentCore Runtime 的 OpenTelemetry 自动生成）

| span | 含义 | 关键属性 |
|-|-|-|
| `POST /invocations` | 一次 Agent 调用的入口 | `session.id` |
| `invoke_agent Strands Agents` | Strands Agent 一轮完整执行 | `gen_ai.usage.*`、`gen_ai.agent.tools` |
| `execute_event_loop_cycle` | Agent 的一次「思考—工具」循环 | — |
| `chat us.amazon.nova-2-lite-v1:0` | 一次 Nova 模型调用 | `gen_ai.usage.input_tokens`、`output_tokens`、`gen_ai.response.finish_reasons` |
| `execute_tool <工具名>` | Agent 执行一次工具 | `gen_ai.tool.name`、`gen_ai.tool.status` |
| `mcp tools/call <工具名>` | 通过 MCP 调后端 `/mcp` | `gen_ai.tool.call.result`、远端 `d34eet9di14ygu.cloudfront.net:443` |
| `mcp tools/list` | 列出后端提供的工具 | — |

## 运维说明

`mcp tools/call` span 的 `gen_ai.tool.call.result` 记录了工具返回的业务数据（供应商、金额），不包含令牌和密码。`aws/spans` 只有本账号能读，保留期跟随 Transaction Search 的设置。
