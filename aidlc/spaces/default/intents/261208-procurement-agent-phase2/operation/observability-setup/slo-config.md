# 服务目标（SLO）：二期 AI 补货凑单助手

依据：Q2=A；需求 NFR3（「今天该补哪些货」端到端 P95 不超过 30 秒，线上测量）、NFR4、NFR5。窗口一律为 30 天滚动。

| 用户旅程 | SLI | 测量 | SLO | 错误预算（30 天） | 告警 |
|-|-|-|-|-|-|
| 打开网站并登录、看今日补货 | 巡检成功次数 / 巡检次数 | `CloudWatchSynthetics SuccessPercent`（`qimu-p2-site`，每 15 分钟，共 2,880 次） | 99% | 约 29 次巡检失败（约 7 小时） | 连续 2 次失败（`qimu-p2-sev2-site-canary-failed`） |
| 网站请求 | 非 5xx 请求占比 | `AWS/CloudFront 5xxErrorRate` | 99% | 1% 的请求 | 持续 15 分钟超过 1%（`qimu-p2-sev2-cloudfront-5xx`） |
| 问助手一次 | Agent 调用延迟 P95 | `AWS/Bedrock-AgentCore Latency`，后端连接的端点 | ≤ 30 秒 | — | 1 小时 P95 > 25 秒（`qimu-p2-sev3-agent-latency-p95`） |
| 问助手一次 | 回答失败占比（「暂时无法回答」或调用报错） | （`SystemErrors` + `UserErrors` + `AgentInvokeFailures`）/ `Invocations` | ≤ 5% | 5% 的调用 | 1 小时 > 4%，至少 5 次调用（`qimu-p2-sev3-agent-error-rate`） |

## 当前测量（基线不足）

部署到现在不到 2 小时，只有冒烟检查和巡检的少量数据，SLO 是按需求和 Q2 定的目标，还不是由基线推出来的。

| SLI | 2026-12-09 测量 |
|-|-|
| 巡检 | 11:27 首次运行 PASSED |
| Agent 调用延迟 | 10:00–11:00 两次调用中最大值 9.83 秒（`AWS/Bedrock-AgentCore Latency`）；冒烟对话端到端约 7–11 秒 |
| Agent 错误 | 0 |
| 离线评估 P95（v5，55 题） | 7.4 秒（`evaluation/results/summary.md`） |

## 错误预算怎么用

- 预算剩余超过一半：按计划发布 v6 到 STAGING。
- 剩余少于四分之一：暂停 Agent 发布，先查原因；必要时把助手退回规则版。
- 用完：只修可靠性问题。PROD 切换另外还要满足评估门禁（安全场景 100%、红线 0、验收至少 24/25），两者都满足才发布。

## 不纳入 SLO

- 回答内容是否正确由离线评估和发布门禁衡量，不放进线上 SLO（线上没有标准答案）。
- 巡检不问助手（Q3=B），所以助手可用性只由真实调用的错误率反映。没有人用的时段，助手的问题发现不了。
