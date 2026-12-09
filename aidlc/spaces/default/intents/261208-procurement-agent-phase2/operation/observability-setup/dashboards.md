# 仪表盘：二期 AI 补货凑单助手

依据：需求 FR7.1–FR7.4、NFR3、NFR5；`observability-setup-questions.md`（Q1=B、Q2=A、Q3=B）；`deployment-execution/deployment-log.md`。
实现：`qimu-procurement/deploy/cfn/monitoring-stack.yaml`（堆栈 `qimu-monitoring`），用 `bash qimu-procurement/deploy/scripts/06-monitoring.sh` 部署，2026-12-09 11:28 创建，11:39 最后一次更新。

账号里已经有一个同事创建的 `qimu-procurement` 仪表盘，还有 `qimu-*` 告警（属于堆栈 QimuPhase2 等）。本项目的监控资源一律用前缀 `qimu-p2-`，不改动那些资源。

## 本项目的观测入口

| 入口 | 看什么 | 地址 |
|-|-|-|
| CloudWatch 仪表盘 `qimu-p2-procurement` | 告警状态、网站和 Agent 的黄金信号 | https://us-east-1.console.aws.amazon.com/cloudwatch/home?region=us-east-1#dashboards/dashboard/qimu-p2-procurement |
| CloudWatch GenAI Observability | 按 Session 和 Trace 看 Agent 轨迹（FR7.1） | CloudWatch 控制台 → GenAI Observability → Bedrock AgentCore → `QimuProcurementAgent_QimuProcurementAgent` |
| Web 运行记录页 | 管理员看会话列表、单个会话的完整轨迹、单次工具调用（FR7.2、FR7.3）；从采购单跳到生成它的会话（FR7.4） | https://d34eet9di14ygu.cloudfront.net/agent-runs |
| Logs Insights 保存查询 `qimu-p2/01`–`06` | 单个会话、工具调用、令牌、长程任务、错误 | 见 `log-queries.md` |

## 仪表盘布局（从上到下）

| 行 | 部件 | 数据 | 对应黄金信号 |
|-|-|-|-|
| 1 | 说明 | SLO 数值、观测入口 | — |
| 2 | 告警状态 | 6 个 `qimu-p2-*` 告警 | — |
| 3 | 网站巡检成功率 | `CloudWatchSynthetics SuccessPercent`（`qimu-p2-site`），标出 SLO 99% | 错误、可用性 |
| 3 | CloudFront 请求数和 5xx 比例 | `AWS/CloudFront Requests`、`5xxErrorRate` | 流量、错误 |
| 3 | EC2 CPU 和状态检查 | `AWS/EC2 CPUUtilization`、`StatusCheckFailed` | 饱和度 |
| 4 | Agent 调用次数、会话数、错误 | `AWS/Bedrock-AgentCore Invocations`、`Sessions`、`SystemErrors`、`UserErrors`（STAGING 端点），`Qimu/Web AgentInvokeFailures` | 流量、错误 |
| 4 | Agent 调用延迟 | `AWS/Bedrock-AgentCore Latency` P50、P95，标出 SLO 30 秒和告警线 25 秒 | 延迟 |
| 4 | Nova 令牌 | `AWS/Bedrock InputTokenCount`、`OutputTokenCount`（`us.amazon.nova-2-lite-v1:0`，账号内全部调用，含评估） | 成本 |
| 5 | 工具调用次数和耗时 | `aws/spans` 中 `execute_tool *` span | 单工具调用 |
| 5 | 最近的 Agent 会话 | `aws/spans` 中 `invoke_agent Strands Agents` span（会话编号、秒数、令牌） | 单 Session、长程任务 |
| 6 | 后端异常和 Agent 调用失败 | `/qimu/web` 的 backend 日志 | 错误 |

Agent 指标看的是后端当前连接的端点（SSM `/qimu/agent/qualifier`，现在是 STAGING）。后端改连 PROD 后，运行 `AGENT_ENDPOINT=PROD bash qimu-procurement/deploy/scripts/06-monitoring.sh` 更新仪表盘和告警。

## 展示用

演示「上线可观测性」时按这个顺序截图：仪表盘第 2–4 行 → GenAI Observability 的一个会话轨迹（模型调用、`replenishment_overview`、`my_orders` 工具 span）→ Web 运行记录页的同一会话。截图放 `qimu-procurement/presentation/assets/`。
