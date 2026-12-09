# Code Quality Assessment

## 测试

| 范围 | 位置 | 框架 | 说明 |
|---|---|---|---|
| 后端单元/接口 | `backend/tests/{core,engine,identity,masterdata,purchase}/` | pytest | 每个测试独立 SQLite（`.pytest-tmp/`） |
| 一期验收 | `backend/tests/acceptance/` | pytest | 22 个验收场景（`test_phase1.py`）+ 模拟回归（`test_simulation.py`），对照 `test-data/answer_key/` |
| 二期助手 | `backend/tests/assistant/test_chat.py`（9 个） | pytest | AC-04（聊天确认不提交）、AC-11（制度出处）、AC-13（含糊写入不改数据）、上下文绑定会话、经理不能代批、云端看不到身份 |
| AgentCore 适配 | `backend/tests/cloud/test_agentcore.py`（3 个）、`agentcore/tests/test_runtime.py` | pytest + Mock | 不调用 AWS |
| MCP | `backend/tests/mcp_gateway/test_mcp.py`（7 个） | pytest + mcp SDK 客户端 | 发现与调用、令牌隔离、Host/Origin、会话重验、过期 |
| 知识 | `backend/tests/knowledge/`、`knowledge_acceptance/` | pytest | 出处、比较题、拒答、模拟案例隔离 |
| 前端 | `frontend/src/**/*.test.ts(x)` | Vitest + Testing Library | 含 `AssistantView.test.tsx`、`McpAccess.test.tsx` |
| 合成算例 | `test-data/knowledge/validate_scenarios.py` | 标准库 | 独立复算 12 个案例 |

覆盖率门槛：后端与前端各 80% 行覆盖（`scripts/verify.sh`、`vitest.config.ts`）。本次扫描未运行测试；`PHASE2.md` 与 `knowledge/README.md` 记录的最近结果为后端 156、前端 78 个测试通过。

## 检查与格式化

- 后端：ruff（E、F、W、I、B、UP、SIM、RUF，行宽 100）、mypy strict；抑制项很少（`cloud.py` 3 处 `type: ignore[import-untyped]`，`main.py`/`seed/__main__.py` 3 处 `noqa: F401`）。
- 前端：ESLint、Prettier、`tsc --noEmit`。
- 未发现 TODO/FIXME/HACK。

## CI/CD

没有 CI 流水线文件；合并门禁是本地 `bash qimu-procurement/scripts/verify.sh`。没有部署流水线。

## 文档

中文文档齐全：根 README（启动与验证）、PHASE2.md、agentcore/README.md（安全边界、部署步骤、成本测算约 12.24 美元/月仅推理层）、backend/README.md（模块约定）、knowledge/README.md、Skill 与客户端配置。模块 docstring 写明安全边界。

## 质量评分（good / fair / poor）

| 维度 | 评分 | 说明 |
|---|---|---|
| 命名 | good | 清楚，中英文分工一致 |
| 函数大小 | fair | `assistant/service.chat()` 约 130 行、分支深；`purchase/service.py` 693 行 |
| 错误处理 | good | 统一 `AppError`；外部调用失败安全降级；但降级没有可追踪记录 |
| 测试覆盖 | good | 安全场景和验收场景都有测试 |
| 重复 | fair | `READ_INTENTS` 两处定义；助手与 MCP 各自包装同一组服务；知识白名单域名在后端和前端各一份 |
| 死代码 | good | 未发现 |

## 技术债与与本意图相关的差距

1. **助手不是 Agent**：`assistant/intents.py` 与 `service.chat()` 是正则 + 固定顺序路由；Nova 只对关键词分类，返回值仅在本地规则未命中时使用。新问法要改正则，扩展性差，且分支顺序决定行为。
2. **可观测性缺失**：后端只有 3 处日志（`assistant/cloud.py` 两处 warning、`core/errors.py` 未处理异常）；没有请求 ID、会话 ID、工具调用记录、轨迹、耗时或 token 用量；MCP 工具调用不记录；Runtime 关闭访问日志。
3. **没有评估与迭代数据**：只有知识检索的 12 条 `quality-checks.json` 和 12 条合成算例；没有对话路由/答复质量的评估集、打分或回放机制。
4. **对话不持久化**：消息只在浏览器内存；服务端只有签名上下文（30 分钟）和草稿原始提问。
5. **两套工具定义**：Web 助手直接调 `purchase.service`，MCP 另外包装 5 个工具；Agent 化时宜统一。
6. **部署缺口**：只有 Runtime 的 CloudFormation 模板与 Dockerfile；Web 后端、前端、数据库、密钥、IAM、日志都没有部署配置；Runtime 当前 IAM 设计只允许调 Nova，不能访问业务数据。
7. **种子路径**：代码优先读 `test-data/data/`，仓库只有 `test-data/data 2/`（回退可用，但目录名带空格）。
8. **前端类型手工维护**：`lib/types.ts` 与后端 schema 无自动同步。
9. **无 CI**。
