# Architecture

## Architecture Analysis

### System Overview

单仓库（`juyun`）里有三个可运行部分，全部在 `qimu-procurement/` 下：

1. `backend/`：FastAPI 单体，挂载一期 REST（`/api/v1/...`）、二期助手（`/api/v1/assistant/*`）、MCP 令牌签发（`/api/v1/mcp-token`）和 MCP Streamable HTTP 端点（`/mcp`）。SQLAlchemy 2 + Alembic，本地 SQLite，部署时可换 MySQL。
2. `frontend/`：Next.js 16 App Router，浏览器只访问同源 `/api/*` 与 `/mcp`，由 Next.js rewrites 转发到后端，以便携带 HttpOnly Cookie `qm_session`。
3. `agentcore/`：独立的无状态 FastAPI 容器（`qimu-nova-router`），作为 Bedrock AgentCore Runtime 运行，调用 Nova Lite 做意图分类。

`skills/` 和 `knowledge/` 是文档与配置；`test-data/` 提供种子数据、标准答案和合成算例。

### Architectural Style

模块化单体 + 一个可选的外部无状态分类服务。后端按业务模块分包（`identity`、`masterdata`、`engine`、`purchase`、`simulation`、`assistant`、`knowledge`、`mcp_gateway`），每个模块提供 `router`，在 `app/main.py` 挂接。证据：`app/main.py` 一个 `FastAPI` 实例挂全部路由；同一数据库会话依赖 `app/db/session.get_db`。

### Component Relationships

```mermaid
flowchart LR
  Browser[Browser] --> FE[Next.js frontend]
  FE -->|rewrite api and mcp| API[FastAPI backend]
  IDE[IDE or Quick MCP client] -->|Bearer MCP token| MCP[mcp_gateway /mcp]
  MCP --> API
  API --> ID[identity]
  API --> AS[assistant]
  API --> PU[purchase]
  API --> SI[simulation]
  AS --> PU
  AS --> KN[knowledge]
  AS --> MD[masterdata]
  AS -->|optional keywords only| CL[assistant.cloud]
  CL -->|InvokeAgentRuntime| RT[AgentCore Runtime qimu-nova-router]
  RT -->|Converse| NOVA[Bedrock Nova Lite]
  MCP --> PU
  MCP --> KN
  PU --> EN[engine]
  PU --> MD
  SI --> MD
  SI --> PU
  ID --> DB[(SQLite or MySQL)]
  MD --> DB
  PU --> DB
```

文字说明：浏览器经 Next.js 转发访问 FastAPI；IDE 客户端用 MCP 令牌访问 `/mcp`。FastAPI 内部：`assistant` 调用 `purchase`、`knowledge`、`masterdata`，在需要时经 `assistant.cloud` 调 AgentCore Runtime，Runtime 再调 Nova Lite。`mcp_gateway` 复用 `purchase` 和 `knowledge`。`purchase` 调用纯函数补货引擎 `engine` 与 `masterdata`，所有持久化落在同一个关系数据库。

### Data Flow

- 种子：`app/seed` 从 `test-data/data/`（不存在时用 `test-data/data 2/`）导入 CSV，重建表。
- 读：`purchase.get_overview/get_plan` 读取主数据、库存快照、WMS 在途、本系统在途、销量和起订额，组装 `EngineInput`，交给 `engine.planner.compute()`（纯函数、确定性）。
- 写：草稿、修改、确认、审批都在 `purchase.service` 内完成，先 `lock_mutations()`（对 `check_date` 行做空更新作为串行锁），写业务行和 `audit_event`，由路由处理函数统一 `db.commit()`。
- 助手：`/assistant/chat` 在同一请求事务内调用上述服务；生成草稿时把原始提问写入 `purchase_order.assistant_generation_question`，与 `GENERATED` 审计事件一起提交。
- 外发数据：只有 `intents.cloud_features()` 从固定词表抽出的关键词会发送给 AgentCore；不发送原文、用户、供应商、单号或金额。

### Key Design Decisions

- **一期服务是数字和权限的唯一来源**：助手与 MCP 都调用 `purchase.service` 的同一函数，权限检查（`require_role`、供应商归属）在服务层。
- **确定性优先、模型只做分类**：模型不能执行工具、不能生成金额或答案文本；失败时回退到本地规则（`assistant/cloud.py`、`agentcore/runtime.py`）。
- **聊天唯一写路径**：只有完整匹配 `intents.NAMED_DRAFT_PATTERNS` / `BARE_DRAFT_PATTERN` 的请求能调用 `purchase.create_draft`。
- **MCP 隔离凭据**：从一期会话派生 HMAC 签名、≤1 小时、`aud=qimu:mcp:read` 的令牌，每次请求重新校验底层会话；拒绝 Cookie、查询参数和多个 Authorization；无状态，只接受 POST；Host/Origin 白名单防 DNS 重绑定。
- **无状态对话**：服务端不存对话；只回传 HMAC 签名的"上一个供应商"上下文令牌（`v1.<supplier>.<expiry>.<sig>`，30 分钟，以会话令牌为密钥）。
- **金额精度**：自定义列类型 `Money`（SQLite 存文本、其他库 `NUMERIC(12,2)`），拒绝浮点。

### Improvement Opportunities

- 用真正的 Agent（Nova 选择并调用只读工具、组织答复）替代正则路由，同时保留写操作的确定性守卫。
- 增加会话、请求、工具调用和完整轨迹记录（目前几乎没有日志），以及评估与迭代数据集。
- 把 `assistant` 与 `mcp_gateway` 的工具定义统一为一套（目前两边各自调用 `purchase.service`）。
- 设计 AWS 部署（目前只有 Runtime 模板）与 CI。

## Interaction Diagrams

### 1. 采购员在 Web 助手查询供应商方案（当前实现）

```mermaid
sequenceDiagram
  participant U as Buyer browser
  participant FE as AssistantView
  participant API as POST /api/v1/assistant/chat
  participant S as assistant.service.chat
  participant P as purchase.service
  participant E as engine.compute
  U->>FE: 北岸布艺怎么凑单
  FE->>API: message and optional context token
  API->>S: chat with session_key and classify
  S->>S: normalize, BYPASS, EDIT, explicit_draft, policy_key, knowledge checks
  S->>S: match supplier name in master data and check owner
  S->>P: get_plan for supplier
  P->>E: compute EngineInput
  E-->>P: SupplierPlan
  P-->>S: plan dict
  S-->>API: ChatReply with reply, links, sources, signed context
  API-->>FE: JSON, Cache-Control no-store
```

文字说明：前端把问题和上一轮的上下文令牌发给后端；`chat()` 依次跑注入检查、修改检查、草稿检查、制度和知识检查，然后在主数据里匹配供应商名称并核对归属，调用 `purchase.get_plan`，按模板拼接中文答复，返回页面链接和新的签名上下文。

### 2. 规则未命中时调用 Nova 分类（当前实现）

```mermaid
sequenceDiagram
  participant S as assistant.service.chat
  participant C as assistant.cloud.classify_read
  participant R as AgentCore Runtime /invocations
  participant N as Bedrock Nova Lite
  S->>S: cloud_features extracts fixed keywords
  S->>C: keywords only
  alt QM_AGENTCORE_RUNTIME_ARN not set or invalid
    C-->>S: None
  else configured
    C->>R: invoke_agent_runtime with random session id
    R->>N: converse, system instruction, maxTokens 20, temperature 0
    N-->>R: one token
    R-->>C: intent JSON
    C-->>S: allowlisted intent or None
  end
  S->>S: map intent to local handler or fallback text
```

文字说明：只有在角色分支的本地规则都没命中时，后端才把固定词表关键词发给 Runtime；Runtime 用 Nova Lite 返回 `overview`、`plan`、`policy`、`orders`、`approvals` 或 `unknown`；后端再把枚举映射到本地处理函数。未配置 ARN、调用失败、响应不合规时都返回 `None`，走默认提示。

### 3. 采购员在聊天中生成草稿

```mermaid
sequenceDiagram
  participant U as Buyer
  participant S as assistant.service.chat
  participant P as purchase.service.create_draft
  participant DB as Database
  U->>S: 给北岸布艺生成采购单草稿
  S->>S: explicit_draft fullmatch and exact supplier owned by buyer
  S->>P: create_draft
  P->>DB: lock, void old draft, new PO and lines, GENERATED audit
  S->>DB: set assistant_generation_question
  S-->>U: draft summary and link to /orders/po_no
  Note over U: 确认提交必须在采购单页面本人操作
```

### 4. IDE 客户端通过 MCP 查询

```mermaid
sequenceDiagram
  participant W as Web user
  participant T as POST /api/v1/mcp-token
  participant C as IDE MCP client
  participant M as McpEndpoint /mcp
  participant F as ReadOnlyServer tool
  W->>T: phase 1 session cookie
  T-->>W: qm_mcp_v1 token, at most 3600 s
  W->>C: put token in env var
  C->>M: POST JSON-RPC with Bearer token
  M->>M: check Origin, Host, signing key, token and session
  M->>F: call tool with request-scoped user
  F->>F: reject undeclared arguments
  F-->>C: read-only result or ToolError
```

文字说明：用户在网页登录后签发只读 MCP 令牌并交给客户端；每个 MCP 请求都校验来源、主机、签名、有效期和底层会话，然后以该用户身份调用只读工具；工具参数之外的字段（如 `user_id`）被拒绝。
