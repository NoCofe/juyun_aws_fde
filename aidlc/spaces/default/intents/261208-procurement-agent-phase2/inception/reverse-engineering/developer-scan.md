# 逆向工程 · 开发者代码扫描（juyun，全量重扫）

- 意图：`261208-procurement-agent-phase2`
- 分支 / 提交：`phase2-procurement-assistant` / `0b053b396c09c91fef6dd042d4aecce592148b47`
- 广度：全量（快照路径 `./`）；深度：Minimal
- 方法：只读代码，按文件夹逐层列出；没有运行任何测试、构建或程序。

## Developer Code Scan Results

### Scan Coverage
- **Analyzed deeply**:
  - qimu-procurement/backend/app/assistant/
  - qimu-procurement/backend/app/mcp_gateway/
  - qimu-procurement/backend/app/knowledge/
  - qimu-procurement/backend/app/main.py
  - qimu-procurement/backend/app/core/
  - qimu-procurement/backend/app/db/
  - qimu-procurement/backend/app/identity/
  - qimu-procurement/backend/app/purchase/api.py
  - qimu-procurement/backend/app/purchase/models.py
  - qimu-procurement/backend/app/purchase/service.py（草稿、修改、确认、审批、审计写入部分）
  - qimu-procurement/backend/app/engine/rules.py
  - qimu-procurement/backend/app/simulation/
  - qimu-procurement/backend/migrations/versions/phase2/
  - qimu-procurement/backend/pyproject.toml
  - qimu-procurement/backend/alembic.ini
  - qimu-procurement/backend/README.md
  - qimu-procurement/agentcore/（runtime.py、Dockerfile、.dockerignore、pyproject.toml、runtime-stack.yaml、README.md、tests/；uv.lock 只取版本）
  - qimu-procurement/skills/
  - qimu-procurement/knowledge/
  - qimu-procurement/frontend/src/features/assistant/
  - qimu-procurement/frontend/src/app/assistant/
  - qimu-procurement/frontend/src/lib/endpoints.ts
  - qimu-procurement/frontend/package.json
  - qimu-procurement/frontend/next.config.ts
  - qimu-procurement/frontend/vitest.config.ts
  - qimu-procurement/scripts/
  - qimu-procurement/README.md
  - qimu-procurement/PHASE2.md
  - test-data/knowledge/README.md
  - test-data/data-requirements.md
- **Skimmed only**:
  - .gitignore（项目自有部分，用于确定跳过范围）
  - qimu-procurement/backend/.env.example、qimu-procurement/frontend/.env.example、qimu-procurement/frontend/.gitignore
  - qimu-procurement/frontend/src/lib/api.ts、labels.ts
  - test-data/knowledge/scenario_evaluation.json、validate_scenarios.py（结构与函数名）
  - qimu-procurement/backend/app/engine/planner.py、engine/types.py（只看函数签名与常量）
  - qimu-procurement/backend/app/masterdata/（模型与函数签名）
  - qimu-procurement/backend/app/seed/（函数签名与常量）
  - qimu-procurement/backend/app/purchase/schemas.py
  - qimu-procurement/backend/migrations/versions/u1/、u3/、env.py
  - qimu-procurement/backend/tests/（测试函数名与数量）
  - qimu-procurement/agentcore/uv.lock、qimu-procurement/backend/uv.lock（只取关键包版本）
  - qimu-procurement/frontend/src/features/（一期页面：approvals、audit、auth、orders、replenishment、simulation）
  - qimu-procurement/frontend/src/components/、src/styles/、src/mocks/、src/lib/（其余文件）
  - qimu-procurement/frontend/AGENTS.md、DESIGN-SYSTEM.md、README.md、public/
  - test-data/answer_key/、test-data/data 2/（表头）
- **Left out**:
  - .kiro/、.aidlc/、aidlc/（AI-DLC 安装和工作区）
  - AGENTS.md（整份是 AI-DLC 标记段）及 .gitignore 的 AI-DLC 标记段
  - fde-practice/、.archify/（.gitignore 忽略）
  - qimu-procurement/backend/.venv/、.data/、.pytest-tmp/、.mypy_cache/、.ruff_cache/、.env、.coverage、coverage.json（忽略或生成内容）
  - qimu-procurement/frontend/node_modules/、.next/、coverage/、tsconfig.tsbuildinfo（忽略或生成内容）
  - 所有 `__pycache__/`
  - qimu-procurement/frontend/package-lock.json（锁文件，未逐行阅读）

### Packages Found
- `qimu-procurement-backend` — Web API 服务 — Python 3.12 — 一期采购业务（补货引擎、采购单、审批、审计、模拟）+ 二期助手 `/assistant/chat`、只读 MCP `/mcp`、知识问答
- `qimu-nova-router` — AgentCore Runtime 容器 — Python 3.12 — 无状态 HTTP 服务，调用 Bedrock Nova Lite 把文本分成 6 个意图枚举之一
- `frontend` — Web 前端 — TypeScript / Next.js 16 / React 19 — 一期工作台页面 + 二期 `/assistant` 对话页和 MCP 令牌面板
- `skills/procurement-assistant` — IDE Skill（Markdown）— 指导 Codex / Claude Code / Kiro 通过只读 MCP 查询
- `test-data/knowledge` — 合成算例与独立复算脚本 — Python 标准库

### Build System
- **Type**: uv（Python，两个独立项目，`package = false`）；npm（前端）；Docker（AgentCore ARM64 镜像）；CloudFormation（Runtime 资源）
- **Config Files**: `qimu-procurement/backend/pyproject.toml`、`backend/uv.lock`、`backend/alembic.ini`；`qimu-procurement/agentcore/pyproject.toml`、`agentcore/uv.lock`、`agentcore/Dockerfile`、`agentcore/runtime-stack.yaml`；`qimu-procurement/frontend/package.json`、`package-lock.json`、`next.config.ts`、`tsconfig.json`、`eslint.config.mjs`、`vitest.config.ts`；`qimu-procurement/scripts/verify.sh`
- **Build Dependencies**: frontend → backend（Next.js rewrites `/api/*` 和 `/mcp` 到 `QM_BACKEND_URL`）；backend → agentcore（可选，经 boto3 `bedrock-agentcore.invoke_agent_runtime`，仅当设置 `QM_AGENTCORE_RUNTIME_ARN`）；agentcore → Bedrock `converse`；backend seed → `test-data/`；skills → backend `/mcp`

### APIs Discovered
- REST（FastAPI，前缀 `/api/v1`）— `backend/app/*/api.py`、`mcp_gateway/auth.py` — 23 个端点（auth 3、补货/采购单/审批/审计 12、模拟 5、助手 2、MCP 令牌 1）
- MCP Streamable HTTP（官方 `mcp` SDK FastMCP，无状态、JSON 响应）— `backend/app/mcp_gateway/server.py`，挂在 `/mcp`（只接受 POST）— 5 个只读工具
- AgentCore Runtime HTTP — `agentcore/runtime.py` — `GET /ping`、`POST /invocations`

### Frameworks & Libraries
- FastAPI — 0.165.2（锁定）— 后端与 Runtime HTTP
- SQLAlchemy — 2.0.59 — ORM
- Alembic — 1.20.1 — 迁移
- Pydantic / pydantic-settings — 2.14.4 / 2.16.4 — 校验与配置
- mcp（官方 Python SDK）— 1.30.0 — MCP 服务器
- boto3 — 1.44.20 — AgentCore 与 Bedrock 调用
- uvicorn — 0.56.0 — ASGI 服务
- Next.js — 16.5.1；React — 19.3.1 — 前端
- Vitest 5.1.2 + Testing Library + jsdom；ESLint 10；Prettier 3；TypeScript 5
- pytest 9.2.0、pytest-cov 7.1.0、ruff 0.17.6、mypy 2.4.1（strict）

### Test Coverage
- **Test Directories**: `qimu-procurement/backend/tests/`（acceptance、assistant、cloud、core、engine、identity、knowledge、knowledge_acceptance、masterdata、mcp_gateway、purchase）；`qimu-procurement/agentcore/tests/`；前端 `src/**/*.test.ts(x)`（与源码同目录）；`test-data/knowledge/validate_scenarios.py`
- **Test Frameworks**: pytest（后端、Runtime）、Vitest + Testing Library（前端）
- **Coverage Config**: present — 后端 `--cov=app --cov-fail-under=80`（verify.sh）；前端 `vitest.config.ts` `thresholds.lines: 80`

### Code Quality Indicators
- **Linting**: ruff（`backend/pyproject.toml`，line-length 100）、mypy strict；ESLint（`frontend/eslint.config.mjs`）、Prettier（`.prettierrc.json`）、`tsc --noEmit`
- **CI/CD**: 未发现流水线文件（无 `.github/`）；唯一门禁是本地 `qimu-procurement/scripts/verify.sh`
- **Documentation**: 根 README、PHASE2.md、agentcore/README.md、backend/README.md、frontend/README.md、knowledge/README.md、Skill 与客户端配置说明齐全，中文；模块级 docstring 说明安全边界

### Technical Debt Signals
- 二期"助手"不是 Agent：`backend/app/assistant/service.py:355-486` 的 `chat()` 用正则（`assistant/intents.py`）做确定性路由；Nova 只在本地规则都未命中时，对固定词表抽出的关键词（`intents.cloud_features`，`intents.py:129-132`）做一次分类，返回枚举；模型不调用工具、不生成答复文本（`agentcore/runtime.py:19-27, 61-80`）。
- 可观测性基本缺失：整个后端只有 3 处日志（`assistant/cloud.py:44,70` 的 warning，`core/errors.py:74` 的未处理异常）；没有会话 ID、请求 ID、每次工具调用记录、轨迹或指标；MCP 工具调用不记录；Runtime 用 `--no-access-log` 启动。
- 对话不持久化：前端只在内存保存消息（`AssistantView.tsx:102-108`），后端只有一个签名的供应商上下文令牌（`service.py:66-86`，30 分钟），唯一持久化的是生成草稿时的原始问题（`purchase_order.assistant_generation_question`，迁移 `0003`）。
- 没有评估集与迭代数据管线：只有知识检索的 `knowledge/quality-checks.json`（12 条）与 `test-data/knowledge/scenario_evaluation.json`（12 条合成算例）；没有针对对话路由的评估数据或打分。
- 规则路由难以扩展：`intents.py` 中 10 余个正则互相依赖，`chat()` 分支顺序决定行为（例如 `MANUAL` 的复杂排除条件 `service.py:405-410`）。
- 大文件：`purchase/service.py` 693 行、`assistant/service.py` 510 行，多职责。
- 两份 `READ_INTENTS` 重复定义（`assistant/cloud.py:19`、`assistant/intents.py:8`）。
- `seed/loader.py` 读取 `test-data/data/`，仓库里只有带空格的 `test-data/data 2/`（回退路径）。
- 简报中提到的 `app/mcp/`、`app/cloud/` 实际不存在；对应代码在 `app/mcp_gateway/` 和 `app/assistant/cloud.py`，测试在 `tests/cloud/`。
- 未部署：没有 AWS 部署产物（只有 Runtime 的 CloudFormation 模板；Web 后端、数据库、前端无部署配置）。
- 无 CI。

## Handoff Summary
- **Intent-relevant finding**: 现有二期"采购助手"是确定性规则引擎加一个可选的意图分类器。入口 `POST /api/v1/assistant/chat`（`backend/app/assistant/api.py:19-31`）调用 `service.chat()`（`service.py:355-486`），按固定顺序判断：绕过/提示注入词 → 修改请求 → 明确的草稿请求（唯一写路径，`purchase.create_draft` 并记录原始问题）→ 制度问题 → 知识问答（`app/knowledge/retrieval.py` 别名匹配 24 张卡）→ 角色分支（经理查待审批；采购员查供应商方案、凑单检查、采购单状态、总览）→ 最后才可能调用 `cloud.classify_read`（`assistant/cloud.py:36-71`）把关键词发给 AgentCore Runtime，Nova Lite（`amazon.nova-lite-v1:0`，`maxTokens 20`、`temperature 0`）返回 `overview|plan|policy|orders|approvals|unknown`。没有配置 Runtime ARN 时完全不调用模型。只读 MCP（`app/mcp_gateway/server.py`）暴露 5 个工具，复用一期服务与角色权限，使用独立 HMAC 签名的短期令牌（`mcp_gateway/auth.py`，≤1 小时）。日志、会话、工具调用和轨迹都没有记录。
- **Risks / follow-up**: ① 重新设计 Agent 时必须保留现有安全边界：聊天不能确认、提交、审批、驳回或修改草稿（AC-04、AC-13，`tests/assistant/test_chat.py`）；数据读取必须走一期服务并受角色和供应商归属约束；MCP 只读、令牌不能用于 REST。② 一期 22 个验收场景和 `test-data/answer_key/` 精确金额必须保持通过（`tests/acceptance/`）。③ 金额全部是 `Decimal`，Agent 生成的任何数字都要来自工具返回值，不能由模型计算。④ 草稿来源追溯依赖 `assistant_generation_question` 列和 `GET /assistant/traces/{po_no}`，新设计要兼容或迁移。⑤ 现有 Runtime 是"分类器"而不是"Agent"，IAM 和 CloudFormation 模板（`agentcore/runtime-stack.yaml`）只授 Nova 调用，换成带工具的 Agent 需要重新设计权限与网络（Runtime 访问业务数据的路径）。⑥ 尚无 CI 和任何 AWS 部署，部署和可观测性需要从零设计。
