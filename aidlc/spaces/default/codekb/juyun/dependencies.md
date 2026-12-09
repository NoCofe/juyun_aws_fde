# Dependencies

库版本见 `technology-stack.md`；组件职责见 `component-inventory.md`。

## 外部依赖

| 依赖 | 使用方 | 方式 | 是否必需 |
|---|---|---|---|
| 关系数据库（SQLite / MySQL） | backend | `QM_DATABASE_URL` | 必需 |
| Bedrock AgentCore Runtime | backend `assistant/cloud.py` | boto3 `invoke_agent_runtime`，需 `QM_AGENTCORE_RUNTIME_ARN` 与 `QM_AGENTCORE_REGION`（默认 us-east-1） | 可选；缺失时只用本地规则 |
| Bedrock Runtime（Nova Lite） | agentcore `runtime.py` | boto3 `converse`，`QM_NOVA_MODEL_ID`、`AWS_REGION` | Runtime 内必需 |
| AWS 凭据 | backend、agentcore | boto3 默认凭据链 | 调用 AWS 时必需 |
| 公开知识原文（Microsoft Learn、Oracle、SAP、GS1） | 前端只做外链 | 请求时不访问 | 否 |
| MCP 客户端（Codex、Claude Code、Kiro、AWS Quick 桌面端） | 调用 `/mcp` | Bearer MCP 令牌 | 否 |
| WMS、Redshift | 无 | 不连接；WMS 只在本地表中模拟 | 否 |

## 环境变量

| 变量 | 组件 | 说明 |
|---|---|---|
| `QM_DEMO_PASSWORD` | backend | 必填，≥8，演示账号初始密码 |
| `QM_DATABASE_URL`、`QM_SEED_DIR`、`QM_SESSION_HOURS` | backend | 数据库、种子目录、会话时长 |
| `QM_AGENTCORE_RUNTIME_ARN`、`QM_AGENTCORE_REGION` | backend | 启用 Nova 分类 |
| `QM_MCP_SIGNING_KEY` | backend | ≥32 字符，启用 MCP |
| `QM_MCP_ALLOWED_HOSTS`、`QM_MCP_ALLOWED_ORIGINS` | backend | MCP Host/Origin 白名单（逗号分隔，直接 `os.getenv`，不经 `Settings`） |
| `QM_NOVA_MODEL_ID`、`AWS_REGION` | agentcore | 模型（白名单校验）与区域 |
| `QM_BACKEND_URL`、`NEXT_PUBLIC_QM_USE_MOCKS` | frontend | 后端地址、mock 模式 |

## 内部依赖（后端模块）

```text
main            -> identity.api, purchase.api, simulation.api, assistant.api, mcp_gateway.auth, mcp_gateway.server, core.errors
assistant       -> purchase.service, masterdata.service, knowledge, identity.service, engine.rules, engine.types, assistant.cloud
assistant.cloud -> core.config, boto3
mcp_gateway     -> purchase.service, knowledge, assistant.policy, identity, db.session, core.errors, mcp SDK
purchase        -> engine, masterdata, identity, db, core.errors
simulation      -> purchase.service, masterdata.service, identity
masterdata      -> db, identity.models, seed.loader (reset_initial_data)
seed            -> all models, test-data CSV
engine          -> (none)
knowledge       -> (none, JSON files)
identity        -> db, core
```

未发现循环导入。`mcp_gateway` 依赖 `assistant.policy`（制度文本在助手包内，被两处共用）。

## 跨包依赖

- frontend → backend：Next.js rewrites `/api/:path*` 与 `/mcp` 到 `QM_BACKEND_URL`；接口类型在 `frontend/src/lib/types.ts` 手工维护（无生成的客户端）。
- backend → agentcore：仅 HTTP 契约 `{"text"}` → `{"intent"}`；两边各自定义意图集合（backend 5 个可用，Runtime 多一个 `unknown`）。
- skills → backend MCP：工具名与参数以 `mcp_gateway/server.py` 为准，`SKILL.md` 和 `mcp-clients.md` 手工同步。
- backend seed / tests → `test-data/`；`test-data/knowledge/validate_scenarios.py` → `backend/app/knowledge/scenarios.json`。
