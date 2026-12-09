# 健康检查报告：二期 AI 补货凑单助手

检查时间：2026-12-09 10:35–10:37（+08:00）。

| 组件 | 检查 | 状态 |
|-|-|-|
| CloudFormation `qimu-web` | 堆栈状态 | CREATE_COMPLETE |
| CloudFormation `qimu-agent-role` | 堆栈状态 | CREATE_COMPLETE |
| CloudFormation `AgentCore-QimuProcurementAgent-default` | `agentcore deploy` 结果 | 部署成功 |
| EC2 后端（`qimu-backend`） | 实例上 `curl :8000/openapi.json` | 通过 |
| EC2 前端（`qimu-frontend`） | 实例上 `curl :3000/` | 通过 |
| CloudFront | 外部访问 `/login`、`/assistant`、`/agent-runs` | 200 |
| 数据库（SQLite） | 迁移到最新（含 0004、0005），首次导入初始数据 | 完成；B01 看到 5 家供应商 |
| AgentCore Runtime | `03-agent.sh status` | STAGING 版本 1 READY；PROD 版本 1 READY |
| Agent 调用链 | 后端 → AgentCore STAGING → 回调 `/mcp` 工具 | 通过：一次对话调用 2 个工具，约 11 秒 |
| Runtime 日志 | 日志组 `…-STAGING` | 有冒烟会话的日志流（`runtime-logs-1b852904…`，与会话编号一致） |
| 轨迹目的地 | `aws xray get-trace-segment-destination` | CloudWatchLogs，ACTIVE |
| `aws/spans` 日志组 | 存储字节数 | 0：Transaction Search 刚开启，按 AWS 说明生效需要几分钟；在 Observability Setup 阶段复查 |
| 日志保留 | 本项目 3 个 Runtime 日志组 | 30 天 |

## 健康指标和错误指标（运维阶段规则）

- 健康：发布脚本的端口检查，CloudFront 页面 200。
- 错误：Runtime 日志组错误、后端 `/qimu/web` 日志组、运行记录中 `status=error` 的轮次。
- 告警和 SLO 在 Observability Setup 阶段定义。

## 结论

Web 系统和 Agent 预发端点可用，冒烟检查全部通过。Agent 发布门禁仍为 BLOCKED（v5），线上后端只连 STAGING，聊天页有预发提示。下一步：Observability Setup 确认轨迹数据，之后做 v6。
