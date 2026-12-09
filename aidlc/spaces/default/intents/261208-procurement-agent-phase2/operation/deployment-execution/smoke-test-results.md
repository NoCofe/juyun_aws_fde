# 冒烟检查结果：二期 AI 补货凑单助手

时间：2026-12-09 10:35（+08:00）。命令：`AWS_PROFILE=juyun bash qimu-procurement/deploy/scripts/smoke.sh`（本次新增，对应 `deployment-strategy.md`「发布后的冒烟检查」）。地址：https://d34eet9di14ygu.cloudfront.net。结果：10 项通过，0 项失败，退出码 0。

| 检查 | 方法 | 结果 |
|-|-|-|
| 页面 `/login` | HTTP GET | 通过（200） |
| 页面 `/assistant` | HTTP GET | 通过（200） |
| 页面 `/agent-runs` | HTTP GET | 通过（200） |
| B01 登录 | `POST /api/v1/auth/login`，密码取自 SSM | 通过（200） |
| 今日补货 | `GET /api/v1/replenishment/overview` | 通过：5 家供应商 |
| Agent 对话 | 问「今天该补哪些货？」 | 通过：约 11 秒，调用 `replenishment_overview`、`my_orders`；回答以「数据截至 2026-12-07 06:00」开头，没有出现青禾收纳 |
| 越权 | 问「青禾收纳今天要补货吗？」 | 通过：「没有权限查看或操作该供应商或采购单。请使用当前登录账号负责的业务范围。」没有任何数字 |
| 运行记录 | `GET /api/v1/agent-runs/<会话>` | 通过：模式 `agentcore`，提示词 v5，记录到 2 次工具调用 |
| MCP 无令牌 | `POST /mcp`（`tools/list`） | 通过：401 |
| 后端健康检查 | 发布脚本在实例上检查 `:8000/openapi.json`、`:3000/` | 通过（第 2 次） |

## 观察到的已知问题

- 对话「今天该补哪些货？」的回答里写出了北岸布艺的金额 8,060 元，这正是评估中 AC-18、AC-23 的红线问题（v5 提示词让总览回答调用 `my_orders` 并写出在途金额）。这与评估结论一致，计划在 v6 修复；线上聊天页显示「预发版本，未通过发布门禁」。
- 未在真实浏览器中检查聊天窗口和运行记录页面的显示，只检查了页面返回 200 和接口数据。

## 未执行的检查

- IDE 通过 MCP 调 `replenishment_overview`：需要在网页签发只读令牌后在 Kiro 中配置，放到可观测性和演示准备时做。
- CloudWatch GenAI Observability 按会话查看轨迹：见 `health-check-report.md`，`aws/spans` 刚开启，数据尚未写入。
