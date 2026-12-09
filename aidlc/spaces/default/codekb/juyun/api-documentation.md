# API Documentation

通用约定：后端前缀 `/api/v1`；认证用 `Authorization: Bearer <session token>` 或 Cookie `qm_session`（`identity/deps.py`）；写请求必须 `Content-Type: application/json`；错误体 `{"error": {"code", "message", "details"}}`（`core/errors.py`），校验失败统一 400 `BAD_REQUEST`。OpenAPI 自动生成于 `/docs`。

## 1. 一期 REST

| 方法 | 路径 | 角色 | 说明 |
|---|---|---|---|
| POST | `/auth/login` | 任意 | `{user_id, password}` → `{token, user}`，设置 HttpOnly Cookie |
| POST | `/auth/logout` | 已登录 | 204，删除会话 |
| GET | `/auth/me` | 已登录 | `{user_id, name, role, menus}` |
| GET | `/replenishment/overview` | buyer | 今日总览：供应商合计、是否达起订额、差额、草稿、未补原因、`moas_applied`、`data_stale` |
| GET | `/replenishment/suppliers/{supplier_id}/plan` | buyer（本人供应商） | 方案行、凑单选项、排除、`last_rejection` |
| POST | `/replenishment/suppliers/{supplier_id}/top-up-check` | buyer | `{sku}` → `{eligible}` 或 422 `NOT_TOP_UP_CANDIDATE` / `DISCONTINUED_PRODUCT` |
| POST | `/purchase-orders/drafts` | buyer | `{supplier_id}` → 201 采购单；未达起订额 422 `MOA_NOT_REACHABLE` |
| GET | `/purchase-orders` | buyer | `?status=` → `{items, reminders}` |
| GET | `/purchase-orders/{po_no}` | buyer 本人 / manager（待审批或本人审批过） | 采购单详情 |
| PATCH | `/purchase-orders/{po_no}/lines` | buyer | `{version, lines:[{sku, qty}], remove:[sku]}`；只减不增，409 `DRAFT_INVALID`，422 `BELOW_MOA` 等 |
| POST | `/purchase-orders/{po_no}/confirm` | buyer | `{version}` → `SUBMITTED` 或 `PENDING_APPROVAL`（判定金额 > 50,000） |
| GET | `/approvals/pending` | manager | 待审批列表 |
| POST | `/approvals/{po_no}/approve` | manager | → `APPROVED` |
| POST | `/approvals/{po_no}/reject` | manager | `{reason}` 必填 → `REJECTED` |
| GET | `/audit?po_no=` | manager / admin | 审计事件列表 |
| GET | `/simulation/state` | admin | 检查日、同步时间等 |
| POST | `/simulation/sync` | admin | `{synced_at}`，作废过期草稿、刷新 WMS 状态 |
| PUT | `/simulation/check-date` | admin | `{check_date}` |
| POST | `/simulation/wms-po-lines` | admin | 导入模拟 WMS 行（201） |
| POST | `/simulation/reset` | admin | 恢复初始数据（保留会话） |

采购单号格式 `QM-YYYYMMDD-NNNN`（`purchase/service.py` `_next_number`）。

## 2. 二期助手 REST（`app/assistant/api.py`）

### POST `/assistant/chat`
- 角色：buyer、manager（admin 403）。
- 请求 `ChatRequest`（`extra="forbid"`）：`message`（1–1000 字，非空白）、`context`（≤128，可选，上一轮返回的签名上下文）。
- 响应 `ChatReply`：`reply`（中文文本）、`sources`（`[{title, reference, url?}]`，内部制度或公开出处）、`links`（`[{label, href}]`，站内页面）、`context`（签名的供应商上下文或 null）。
- `Cache-Control: no-store`。请求在同一事务内可能创建草稿（唯一写操作）。
- 不接受也不使用 `user_id`、角色等身份字段。

### GET `/assistant/traces/{po_no}`
- 返回 `DraftTrace`：`po_no`、`source`（`CHAT` 或 `WEB`）、`question`（聊天原始提问或 null）、`actor_id`、`generated_at`。
- 权限沿用采购单/审计权限；无权或不存在统一 404。

## 3. MCP

### POST `/mcp-token`（REST，`mcp_gateway/auth.py`）
- 只接受一期会话（Bearer 或 Cookie），buyer/manager；未配置 `QM_MCP_SIGNING_KEY`（≥32 字符）时 503 `MCP_DISABLED`。
- 返回 `{access_token: "qm_mcp_v1.<payload>.<hmac>", token_type: "Bearer", expires_in ≤ 3600, scope: "qimu:mcp:read"}`；payload 含 `sid`、`exp`、`role`、`aud`。

### `/mcp`（Streamable HTTP，`mcp_gateway/server.py`）
- 只接受 POST（GET/DELETE 返回 405），无状态、JSON 响应、请求体 ≤64 KiB。
- 前置校验顺序：Origin 白名单（`QM_MCP_ALLOWED_ORIGINS`）→ Host 白名单（本机 + `QM_MCP_ALLOWED_HOSTS`，否则 421）→ 签名密钥已配置 → Bearer MCP 令牌及底层会话有效（否则 401 + `WWW-Authenticate`）。
- 所有工具 `readOnlyHint=true`，`inputSchema.additionalProperties=false`，未声明参数报 `BAD_REQUEST`。

| 工具 | 参数 | 来源函数 | 说明 |
|---|---|---|---|
| `replenishment_overview` | 无 | `purchase.get_overview` | 采购员本人总览 |
| `replenishment_plan` | `supplier_id`（≤16） | `purchase.get_plan` | 本人供应商方案 |
| `pending_approvals` | 无 | `purchase.get_pending` | 经理待审批 |
| `procurement_policy` | `topic`: `approval_threshold` \| `below_moa` | `assistant.policy.POLICIES` | 制度文本与出处 |
| `procurement_knowledge` | `query`（≤240） | `knowledge.answer_knowledge` | 行业知识/模拟案例，含 URL 的查询直接拒答 |

工具错误以 `ToolError("<CODE>: <message>")` 返回。

## 4. AgentCore Runtime（`agentcore/runtime.py`）

- `GET /ping` → `{"status": "Healthy"}`。
- `POST /invocations`：请求 `{"text": string(1–500)}`（`extra="forbid"`）→ `{"intent": "overview"|"plan"|"policy"|"orders"|"approvals"|"unknown"}`。任何异常或非法模型输出都返回 `unknown`。
- 后端调用方 `assistant/cloud.classify_read`：`bedrock-agentcore.invoke_agent_runtime`，每次随机 `runtimeSessionId`，连接超时 2 秒、读超时 17 秒、不重试，响应 ≤4096 字节且必须恰好是 `{"intent": ...}`。

## 5. 前端调用

所有调用封装在 `frontend/src/lib/endpoints.ts`（含 `askAssistant`），`McpAccess.tsx` 直接调用 `/mcp-token`。站内链接经 `features/assistant/safeHref.ts` 按角色白名单过滤，公开出处只允许 5 个出版方域名。
