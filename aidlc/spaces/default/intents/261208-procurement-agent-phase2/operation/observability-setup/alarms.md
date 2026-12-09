# 告警：二期 AI 补货凑单助手

依据：Q1=B（只建告警，不发通知，在控制台和仪表盘看状态），Q2=A（SLO 见 `slo-config.md`）。实现在 `qimu-procurement/deploy/cfn/monitoring-stack.yaml`。

所有告警都**没有通知动作**：试用期没有值班，项目负责人在仪表盘 `qimu-p2-procurement` 的「告警状态」部件里查看。以后要加通知，可以在模板中加一个 SNS 主题，并给告警配上 `AlarmActions`。

2026-12-09 11:39 检查时，6 个告警都是 OK。

| 告警 | 级别 | 指标和条件 | 与 SLO 的关系 | 处理 |
|-|-|-|-|-|
| `qimu-p2-sev1-ec2-status-check` | SEV1 | `AWS/EC2 StatusCheckFailed` 最大值 ≥ 1，连续 2 个 5 分钟；缺数据算告警 | 网站整体不可用 | 控制台重启实例；不行按 `rollback-runbook.md` 第 3 步 |
| `qimu-p2-sev2-site-canary-failed` | SEV2 | `CloudWatchSynthetics SuccessPercent` < 100，连续 2 次巡检（30 分钟）；巡检停了也算告警 | 可用性 99%：每 30 天约 29 次巡检失败的预算，连续 2 次失败就提醒 | 打开巡检结果看哪一步失败（登录页、登录接口、今日补货），再看 `/qimu/web` |
| `qimu-p2-sev2-cloudfront-5xx` | SEV2 | `AWS/CloudFront 5xxErrorRate` 平均值 > 1%，连续 3 个 5 分钟 | 可用性 99% 的错误预算 | 同上 |
| `qimu-p2-sev3-agent-latency-p95` | SEV3 | `AWS/Bedrock-AgentCore Latency` P95 > 25 秒，1 小时窗口 | 对话 P95 ≤ 30 秒，提前 5 秒告警 | 用保存查询 `qimu-p2/04` 找最慢的会话，在 GenAI Observability 看是模型还是工具慢 |
| `qimu-p2-sev3-agent-error-rate` | SEV3 | 1 小时内（`SystemErrors` + `UserErrors` + `Qimu/Web AgentInvokeFailures`）/ `Invocations` > 4%，至少 5 次调用才判断 | 助手回答失败 ≤ 5%，提前 1 个百分点告警 | 看 `qimu-p2/05`、`qimu-p2/06`；应急退回规则版：`ASSISTANT_MODE=rules bash qimu-procurement/deploy/scripts/02-app-release.sh` |
| `qimu-p2-sev3-backend-exceptions` | SEV3 | `Qimu/Web BackendExceptions`（后端日志中的未处理异常）15 分钟内 > 5 次 | 接口 500 | 看 `qimu-p2/05` |

## 日志指标

后端以 `--no-access-log` 运行，没有访问日志，所以按应用自己写的事件计数：

| 指标 | 日志过滤 | 来源 |
|-|-|-|
| `Qimu/Web BackendExceptions` | `?"Exception in ASGI application" ?Traceback` | uvicorn 未处理异常 |
| `Qimu/Web AgentInvokeFailures` | `"agent_invoke_failed"` | `app/assistant/agent_client.py` 在调用 AgentCore 失败时写的 JSON 事件 |

## 已知限制

- 「助手回答失败」的分母用的是 AgentCore 调用次数，不包含后端规则优先层直接回答的轮次（rule_first），所以失败率略偏高，判断时偏保守。
- 部署后到 11:39 没有发生过失败，这两个日志指标还没有实际触发过，告警条件只做了语法和部署检查。
