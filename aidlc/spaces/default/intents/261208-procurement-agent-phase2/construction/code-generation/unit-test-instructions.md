# 单元测试说明：二期 AI 补货凑单助手

## 测试框架

- 后端：pytest、FastAPI `TestClient`，依赖由 `qimu-procurement/backend/pyproject.toml` 声明；每个测试使用独立 SQLite 文件。
- Agent：pytest，依赖由 `qimu-procurement/agent/pyproject.toml` 声明；用 Strands 的假模型或替身，不调用 Bedrock。
- 评估：pytest，依赖由 `qimu-procurement/evaluation/pyproject.toml` 声明；用录好的响应样例，不调用后端和 Bedrock。
- 前端：Vitest、@testing-library/react、jsdom，配置在 `qimu-procurement/frontend/vitest.config.ts`；`fetch` 用 `vi.fn` 替换。

## 运行本次工作的测试（从工作区根目录执行）

后端（本次新增和改动的测试，含原有助手测试）：

```bash
uv run --project qimu-procurement/backend pytest qimu-procurement/backend/tests/agent_runs qimu-procurement/backend/tests/mcp qimu-procurement/backend/tests/assistant -q
```

Agent：

```bash
uv run --project qimu-procurement/agent pytest qimu-procurement/agent/tests -q
```

评估：

```bash
uv run --project qimu-procurement/evaluation pytest qimu-procurement/evaluation/tests -q
```

前端（本次新增和改动的测试文件）：

```bash
npm --prefix qimu-procurement/frontend run test -- src/features/assistant src/features/agent-runs
```

## 测试范围（Minimal 策略）

| 测试 | 覆盖 |
|-|-|
| 运行记录三张表建表、恢复初始数据后清空 | FR7.2 |
| 只读令牌看不到 `create_draft` | FR1.2、FR5.1 |
| `may_draft=false` 时 `create_draft` 拒绝且不生成草稿 | FR1.6、NFR1 |
| `may_draft=true` 时生成草稿并返回本人确认链接 | FR1.6 |
| Agent 令牌查别人供应商被拒绝；会话退出后令牌失效 | FR1.3、NFR1 |
| `my_orders`、`top_up_check` 正常返回 | FR1.2 |
| Agent 模式一轮对话写入会话、轮次、步骤 | FR7.2、FR3.3 |
| Agent 失败时返回错误说明且不出现数字 | FR1.8、NFR4 |
| `rules` 模式行为不变（原有助手测试） | FR6.4 v0 |
| 运行记录接口权限、按单号查会话 | FR7.3、FR7.4 |
| Agent 请求解析和响应格式符合调用契约 | FR1.1 |
| 步骤记录不含令牌、摘要截断 | FR7.2、NFR1 |
| 历史消息传入、提示词版本选择 | FR1.5、FR6.4 |
| 工具连接失败时返回错误而不是编造回答 | FR1.8 |
| 数字一致、红线、工具选择判定 | FR6.2 |
| 指标汇总和 P95 计算、门禁判定 | FR6.3、FR6.6 |
| 聊天窗口多轮带同一 `session_id`、显示工具和依据、错误提示 | FR2.1–FR2.3 |
| 运行记录列表和轨迹渲染、无权限状态 | FR7.3 |

## 覆盖率目标

express 方案不设新的覆盖率下限。`bash qimu-procurement/scripts/verify.sh` 已有的后端 `app/` 和前端 `src/` 各 80% 行覆盖率检查保持不变，由 Build and Test 在完整测试套件上检查；本单元的命令不设覆盖率阈值。

## 模拟和测试数据

- 不模拟数据库，用临时 SQLite；测试数据来自 `test-data/`。
- 后端测试用假的 Agent 客户端（实现契约的固定响应），不调用 AgentCore。
- Agent 测试用替身 MCP 工具和假模型。
- 评估测试用 `qimu-procurement/evaluation/tests/fixtures/` 下录好的聊天响应和轨迹。
- 任何单元测试都不读取 AWS 凭据、不发出网络请求。
