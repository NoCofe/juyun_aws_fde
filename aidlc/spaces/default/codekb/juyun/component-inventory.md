# Component Inventory

每个组件一个小节；目录分类见 `code-structure.md`，接口细节见 `api-documentation.md`。

### Core and DB
- 路径：`qimu-procurement/backend/app/core/`、`app/db/`
- 职责：`QM_` 环境变量配置（`Settings`：数据库 URL、种子目录、演示密码、会话时长、AgentCore ARN/区域、MCP 签名密钥）；统一错误与 JSON 写请求中间件；引擎与会话；`Money`、`AwareDateTime` 列类型。
- 依赖：pydantic-settings、SQLAlchemy。

### Identity
- 路径：`app/identity/`
- 职责：用户与会话模型；PBKDF2-SHA256 密码（600,000 次）；随机会话令牌只存 SHA-256；登录、注销、当前用户；`require_role`、`can_access_supplier`；角色菜单。
- 依赖：Core and DB。

### MasterData
- 路径：`app/masterdata/`
- 职责：供应商、商品、起订额、库存快照、WMS 采购行、28 天销量、同步日志、检查日的模型与读写函数；模拟 WMS 行编号 `PO-SIM-n`。
- 依赖：Core and DB、Identity（`buyer_id` 外键）。

### Replenishment Engine
- 路径：`app/engine/`
- 职责：纯函数补货规则（R-01、R-02、R-04、R-06、R-09、R-14、R-15）与 `planner.compute()`：补货行、凑单（按覆盖率从低到高、到达起订额即停）、不补原因、停产排除、数据过期；审批阈值常量 `APPROVAL_THRESHOLD_CNY = 50000`。
- 依赖：无（只依赖 `engine/types.py`）。

### Purchase Orders
- 路径：`app/purchase/`
- 职责：总览、方案、凑单检查、草稿生成/替换、只减修改、本人确认、经理审批/驳回、审计查询、过期草稿作废、WMS 录入状态刷新；`lock_mutations()` 串行化写操作；审计事件 `GENERATED`、`MODIFIED`、`CONFIRMED_*`、`APPROVED`、`REJECTED`、`VOIDED` 等。
- 依赖：Replenishment Engine、MasterData、Identity。

### Simulation
- 路径：`app/simulation/api.py`
- 职责：管理员模拟同步、检查日、WMS 导入、恢复初始数据。
- 依赖：MasterData、Purchase Orders、Seed Loader（经 `masterdata.reset_initial_data`）。

### Seed Loader
- 路径：`app/seed/`
- 职责：读取并校验 `test-data/` CSV，重建全部登记表并导入；初始检查日 2026-12-07、同步时间 06:00 +08:00；保留现有会话。
- 依赖：全部模型；`test-data/data 2/`（或 `test-data/data/`）。

### Procurement Assistant
- 路径：`app/assistant/`
- 职责：`POST /assistant/chat` 与 `GET /assistant/traces/{po_no}`。`intents.py` 用正则判定绕过、修改、确认/审批、草稿、待审批、订单、总览、凑单、方案、制度等意图，并从固定词表抽关键词；`policy.py` 保存 8 条内部制度答复及规则编号；`service.chat()` 按固定顺序路由到 `purchase`/`knowledge` 并用模板拼中文答复；签名上下文令牌记住上一个供应商；生成草稿时保存原始提问。
- 决策顺序（`service.py:355-486`）：`BYPASS` → `EDIT` → `explicit_draft`（唯一写）→ 审批阈值/本人确认制度 → 知识问答（教育类且安全）→ 其他制度键 → `MANUAL`（拒绝确认/审批）→ 经理分支（待审批、否则 Nova 分类）→ 采购员分支（供应商/商品匹配与归属、订单状态、凑单检查、方案、总览、上下文续问、否则 Nova 分类）→ 默认提示。
- 依赖：Purchase Orders、MasterData、Knowledge Retrieval、Identity、AgentCore Nova Router（可选）。

### Knowledge Retrieval
- 路径：`app/knowledge/`
- 职责：确定性别名匹配，不联网、不读业务库；12 个公开主题（`catalog.json`，URL 限 6 个出版方域名）和 12 个模拟案例（`scenarios.json`，`SIM-01`…`SIM-12`）；拒绝涉及实时数据、身份、写操作或含 URL 的问题；比较题须两侧都命中；带数量的案例题不冒用固定算例。
- 依赖：无（只读 JSON 文件）。

### MCP Gateway
- 路径：`app/mcp_gateway/`
- 职责：`/mcp-token` 签发只读短期令牌；`/mcp` Host/Origin/令牌校验并以请求级用户调用 5 个只读工具（`ReadOnlyServer` 禁止额外参数）。
- 依赖：Identity、Purchase Orders、Knowledge Retrieval、Procurement Assistant（`policy.POLICIES`）、mcp SDK。

### AgentCore Nova Router
- 路径：`qimu-procurement/agentcore/`
- 职责：无状态 FastAPI 容器；`/invocations` 用 Bedrock `converse` 调 Nova Lite（模型白名单 `amazon.nova-lite-v1:0`、`us.amazon.nova-2-lite-v1:0`），系统提示要求只输出一个意图词；ARM64 Docker 镜像（非 root uid 10001）；CloudFormation `AWS::BedrockAgentCore::Runtime`（us-east-1、PUBLIC 网络、HTTP 协议、空闲 60 秒、最长 120 秒）。
- 依赖：boto3、Bedrock Runtime。

### Web Frontend
- 路径：`qimu-procurement/frontend/`（除二期助手部分）
- 职责：登录、今日补货、供应商方案、我的采购单、草稿编辑与确认、待审批与审批详情、审计、模拟页面；`AppShell` 按角色控制可见页面；`lib/api.ts` 统一错误与 401 跳转；mock 模式。
- 依赖：后端 REST（经 Next.js rewrites）。

### Assistant Web UI
- 路径：`frontend/src/features/assistant/`、`frontend/src/app/assistant/`
- 职责：对话页（角色推荐问题、消息列表只在内存、上下文令牌保存在 `useRef`、来源与站内链接白名单渲染、新对话清空）；`McpAccess` 面板签发并显示 MCP 令牌（到期自动清除）。
- 依赖：Procurement Assistant、MCP Gateway（`/mcp-token`）。

### Procurement Assistant Skill
- 路径：`qimu-procurement/skills/procurement-assistant/`
- 职责：指导 IDE Agent 何时调用哪个 MCP 工具、如何引用出处、禁止写操作和索要凭据；`references/mcp-clients.md` 给出 Codex、Claude Code、AWS Quick 的配置。
- 依赖：MCP Gateway。

### Knowledge Test Data
- 路径：`test-data/knowledge/`、`qimu-procurement/knowledge/quality-checks.json`
- 职责：12 条合成算例的结构化输入与预期、独立复算脚本（标准库）；12 条知识提问与预期出版方/关键词。
- 依赖：`app/knowledge/scenarios.json`（核对引用与数字）。

### Phase 1 Test Data
- 路径：`test-data/data 2/`、`test-data/answer_key/`、`test-data/data-requirements.md`
- 职责：6 家供应商、23 个商品等种子 CSV；补货标准答案（逐行逐金额）；正式数据格式需求。
- 依赖：无。
