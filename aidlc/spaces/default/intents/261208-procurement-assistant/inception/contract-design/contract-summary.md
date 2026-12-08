# 接口契约：栖木采购 第一期

> 依据：工作单元 `inception/units-generation/unit-of-work.md` 和 `unit-of-work-dependency.md`（依赖和集成点）、组件目录 `inception/domain-design/components.md`（实体）、需求规格 `inception/requirements-analysis/requirements.md`（FR、NFR）、本阶段问题文件 `contract-design-questions.md`（Q1）。

## 1. 契约一览

| # | Provider Unit | Consumer | Mechanism | Owner |
|-|-|-|-|-|
| C1 | U2 u2-replenishment-engine | U3 u3-purchase-order | 进程内共享数据结构（Python 数据类） | U2 |
| C2 | U1 u1-backend-core | U3、U4 | 进程内函数接口（Python） | U1 |
| C3 | U3 u3-purchase-order | U4 u4-simulation-acceptance | 进程内函数接口（Python） | U3 |
| C4 | U1、U3、U4（后端 HTTP 接口） | U5 u5-web-frontend；External: 第二期对话助手、MCP、skill；U4 验收测试 | 同步 REST（HTTP JSON，`/api/v1`） | 各路由的提供单元；整体由 U1 维护 |

## 2. 通用约定（适用于 C4）

- 路径前缀 `/api/v1`；后端自动生成 OpenAPI 文档。
- 鉴权：`POST /api/v1/auth/login` 成功后返回会话令牌。Web 前端用 HttpOnly Cookie `qm_session` 携带；程序调用用 `Authorization: Bearer <token>`。两者校验同一会话。除登录外所有接口都需要登录。
- 金额：JSON 中用字符串表示精确小数，保留 2 位，例如 `"8060.00"`；数量为整数；覆盖率为 4 位小数字符串，例如 `"1.4667"`。
- 时间：ISO 8601 带时区，例如 `"2026-12-07T06:00:00+08:00"`；日期 `YYYY-MM-DD`。
- 单号：`QM-YYYYMMDD-NNNN`。
- 版本：第一期只增加字段和接口，不改已有字段含义；调用方忽略不认识的字段；不兼容修改升 `/api/v2`。
- 错误：统一为 `{"error": {"code": "...", "message": "中文说明", "details": {}}}`。

| HTTP | 含义 | code 示例 |
|-|-|-|
| 400 | 请求不合法 | `BAD_REQUEST` |
| 401 | 未登录或会话过期 | `UNAUTHENTICATED` |
| 403 | 没有权限（不返回任何业务数据） | `FORBIDDEN` |
| 404 | 不存在 | `NOT_FOUND` |
| 409 | 状态冲突 | `DRAFT_INVALID`（details.reason：`VOID`、`NOT_LATEST`、`STALE_VERSION`、`DATA_RESYNCED`、`EXCEEDS_MAX`、`BELOW_MOA`）、`INVALID_STATE` |
| 422 | 业务规则拒绝 | `BELOW_MOA`（details.max_reducible_cny）、`QTY_INCREASE_NOT_ALLOWED`（details.violations）、`EXCEEDS_MAX_STOCK`、`DISCONTINUED_PRODUCT`、`NOT_TOP_UP_CANDIDATE`、`LINE_NOT_REMOVABLE`、`MOA_NOT_REACHABLE`、`REASON_REQUIRED` |

- 枚举：
  - 角色 `role`：`buyer`、`manager`、`admin`。
  - 单据状态 `status`：`DRAFT`（草稿）、`VOID`（已作废）、`SUBMITTED`（已提交）、`PENDING_APPROVAL`（待审批）、`APPROVED`（已批准）、`REJECTED`（已驳回）、`IN_WMS`（已入 WMS）。
  - 作废原因 `void_reason`：`REPLACED`（被新草稿替换）、`DATA_UPDATED`（数据已更新）。
  - 行类型 `line_type`：`REPLENISH`（补货，对应标准答案 `line_type` 的「触发」）、`TOP_UP`（凑单，对应「凑单」）。
  - 不补货原因 `reason_code`：`ON_ORDER_SUFFICIENT`（在途足够）、`SYSTEM_PO_IN_TRANSIT`（已有本系统采购单在途）。停产商品用 `excluded` 列表，`reason_code` 为 `DISCONTINUED`。判断条件见第 6 节补充规则。
- 前端负责把枚举翻译成中文显示。

## 3. C1：补货计算数据结构（U2 提供，U3 使用）

放在 `qimu-procurement/backend/app/engine/types.py`，只用标准库。入口函数 `app.engine.compute(EngineInput) -> EngineOutput`，同样输入输出完全相同。

```yaml
# shared-schema: Python dataclasses (frozen); Decimal for money and ratios
EngineInput:
  check_date: date                 # 检查日
  data_synced_at: datetime         # 数据截至时间（SyncLog 三行中最早的一个）
  suppliers: list[SupplierInput]
SupplierInput:
  supplier_id: str
  supplier_name: str
  moas: list[MoaInput]             # 该供应商全部起订额
  products: list[ProductInput]
MoaInput:
  moa_cny: Decimal
  effective_from: date
ProductInput:
  sku: str
  product_name: str
  status: str                      # ACTIVE | DISCONTINUED
  unit_cost_cny: Decimal
  min_qty: int
  max_qty: int
  on_hand_qty: int
  wms_on_order_qty: int            # OPEN 的 WMS 采购单行合计
  system_on_order: list[SystemOnOrder]   # 本系统已提交、待审批、已批准且未进 WMS 的行
  qty_sold_28d: int
SystemOnOrder:
  po_no: str
  qty: int
EngineOutput:
  check_date: date
  data_synced_at: datetime
  data_stale: bool                 # data_synced_at 早于 check_date 当天 06:00
  suppliers: list[SupplierPlan]    # 只含当天有商品需要补货的供应商
  not_replenished: list[NotReplenished]
SupplierPlan:
  supplier_id: str
  supplier_name: str
  moa: MoaApplied
  next_moa: MoaInput | None        # 检查日之后才生效的下一条
  lines: list[PlanLine]            # meets_moa 为 false 时为候选加满后的行，仅供展示
  triggered_total_cny: Decimal     # 补货行合计
  total_cny: Decimal               # 补货行加凑单行合计
  meets_moa: bool
  gap_cny: Decimal                 # 不够时的差额，够时为 0
  needs_approval: bool             # total_cny 大于 50000
  options: list[str]               # 不够时固定三项：WAIT_NEXT_DAY, NEGOTIATE_WAIVER, REPORT_RISK
  excluded: list[ExcludedProduct]  # 例如停产商品
MoaApplied:
  moa_cny: Decimal
  effective_from: date
PlanLine:
  sku: str
  product_name: str
  line_type: str                   # REPLENISH | TOP_UP
  qty: int
  unit_cost_cny: Decimal
  amount_cny: Decimal
  cover_ratio: Decimal             # 4 位小数
  room_qty: int                    # 补货空间 max - on_hand - on_order
  reason: str                      # 中文理由，例如 受最高库存限制只能加 16 件
ExcludedProduct:
  sku: str
  product_name: str
  reason_code: str                 # DISCONTINUED
NotReplenished:
  supplier_id: str
  sku: str
  product_name: str
  reason_code: str                 # ON_ORDER_SUFFICIENT | SYSTEM_PO_IN_TRANSIT | DISCONTINUED
  po_nos: list[str]                # SYSTEM_PO_IN_TRANSIT 时的单号
  reason: str                      # 中文，例如 已有采购单 QM-20261207-0001 在途
```

规则对应：R-01 到 R-09、R-14（在途 = wms_on_order_qty + system_on_order 之和）、R-15（data_stale）。`not_replenished` 列出现有 + 在途低于或等于最低库存时本该补货、但因在途或停产而不补的商品，以及被本系统采购单覆盖的商品。

## 4. C2：后端核心函数接口（U1 提供，U3、U4 使用）

技术基础（放进并行开发前先合入 `main` 的共用骨架，所有后端单元统一使用）：

- Web 框架 FastAPI；ORM 为 SQLAlchemy 2（声明式模型）；迁移工具 Alembic；数据校验 Pydantic v2。
- 模型基类：`from app.db.base import Base`；会话依赖：`from app.db.session import get_db`（FastAPI 依赖，每个请求一个会话）。
- 路由：每个模块提供一个 `fastapi.APIRouter`，变量名 `router`；在 `app/main.py` 中挂接：`app.include_router(<module>.api.router, prefix="/api/v1")`。U3、U4 只在 `app/main.py` 增加自己的这一行。
- 公共错误类：`from app.core.errors import AppError`，字段 `http_status`、`code`、`message`、`details`；U1 的全局错误处理把它统一转成第 2 节的错误格式。各单元只抛 `AppError`，不自己拼错误响应。
- 当前用户依赖：`from app.identity.deps import current_user`（FastAPI 依赖，返回 `AppUserView`，未登录抛 401）。

```yaml
# shared-schema: Python functions in app/identity and app/masterdata
identity:
  current_user(request, db) -> AppUserView       # db is injected with Depends(get_db); 401 without valid session
  require_role(user, *roles) -> None              # raises Forbidden
  can_access_supplier(db, user, supplier_id) -> bool  # buyer: supplier.buyer_id == user.user_id; others false
AppUserView: { user_id: str, name: str, role: str }
masterdata:
  get_check_date(db) -> date
  get_data_synced_at(db) -> datetime               # min of SyncLog.synced_at
  list_suppliers_for_buyer(db, user_id) -> list[Supplier]
  get_supplier(db, supplier_id) -> Supplier | None
  list_products(db, supplier_id) -> list[Product]
  list_moas(db, supplier_id) -> list[SupplierMoa]
  get_inventory(db, skus, snapshot_date) -> dict[sku, InventorySnapshot]
  wms_open_on_order(db, skus) -> dict[sku, int]    # OPEN WmsPoLine qty summed by sku
  wms_lines_by_source_ref(db, source_ref) -> list[WmsPoLine]
  get_sales_28d(db, skus) -> dict[sku, int]
  set_sync_time(db, synced_at, updated_by=None) -> None  # sets all three SyncLog rows; used by U4 only
  set_check_date(db, check_date) -> None          # used by U4 only
  insert_wms_po_line(db, *, sku, qty, source_ref, wms_po_id=None, status=OPEN) -> WmsPoLine
  reset_initial_data(db) -> None                  # rebuilds tables, reloads test-data and commits; used by U4 only
db:
  get_db() -> iterator[Session]                   # shared FastAPI session dependency per request
  get_session() -> Session                       # explicit session; caller commits and closes
```

## 5. C3：采购单刷新函数（U3 提供，U4 使用）

```yaml
# shared-schema: Python functions in app/purchase
purchase:
  lock_mutations(db) -> None                      # serializes mutations against simulation updates
  void_stale_drafts(db, new_synced_at, actor_id) -> int  # compare sync dates (+08:00); reason DATA_UPDATED
  refresh_in_wms_status(db, actor_id) -> int       # matched SUBMITTED/APPROVED orders become IN_WMS
  clear_all(db) -> None                          # clears orders, lines, sequences and associated audit
```

## 6. C4：后端 HTTP 接口（U5、第二期调用方、U4 验收测试使用）

补充规则（审查后补充）：

- **时间轴**：草稿作废和确认核对只看模拟时间（数据同步时间、检查日），不看真实时钟。确认时如果 `order.data_synced_at` 不等于当前 `get_data_synced_at()`，返回 409 `DRAFT_INVALID`，reason `DATA_RESYNCED`。
- **确认的判断顺序**：先看草稿是否属于当前用户，不是则返回 403（不带数据）；已作废返回 409 `VOID`；未作废但不是这家供应商当天最新的草稿返回 409 `NOT_LATEST`；版本不是最新返回 409 `STALE_VERSION`；数据已重新同步返回 409 `DATA_RESYNCED`；任一行超过最高库存返回 409 `EXCEEDS_MAX`；合计低于起订额返回 409 `BELOW_MOA`。409 的 reason 里不再有 `NOT_OWNER`。
- **起订额总能查到（AC-17、AC-22）**：Overview 增加 `moas_applied`，列出当前采购员负责的每家供应商（含当天不补货的）的 `supplier_id`、`supplier_name`、`moa`、`next_moa`。`plan` 接口对当天没有补货商品的自己负责的供应商返回 200，`lines` 为空、`meets_moa` 为 false、`gap_cny` 为 "0.00"，并带上 `moa`、`next_moa` 和 `not_replenished`，不再返回 404。C1 的 EngineOutput 同样增加 `moas_applied`。供应商没有当前生效的起订额时，`moa` 为 null、保留 `next_moa`，不生成该供应商的补货方案，也不影响其他供应商。
- **多个拒绝原因（AC-12）**：减少数量时如果数量大于建议数量，返回 422 `QTY_INCREASE_NOT_ALLOWED`，`details.violations` 列出所有同时成立的原因，例如 `[{"code": "QTY_INCREASE_NOT_ALLOWED"}, {"code": "EXCEEDS_MAX_STOCK", "room_qty": 0}]`。
- **人名**：Order 增加 `buyer_name`、`approver_name`；AuditEvent 增加 `actor_name`。
- **不补货原因的判断条件**（停产商品只出现在 `excluded`，不进 `not_replenished`；删除 `STOCK_SUFFICIENT`）：
  - `ON_ORDER_SUFFICIENT`：在售，现有 ≤ 最低库存，且现有 + WMS 在途 > 最低库存。
  - `SYSTEM_PO_IN_TRANSIT`：在售，现有 + WMS 在途 ≤ 最低库存，且再加上本系统在途后 > 最低库存；`po_nos` 列出对应单号。
- **凑单检查**：商品是停产的返回 422 `DISCONTINUED_PRODUCT`；在售但不是凑单候选（当天需要补货、没有补货空间、近 28 天无销量）返回 422 `NOT_TOP_UP_CANDIDATE`，`details.reason` 为 `NEEDS_REPLENISHMENT`、`NO_ROOM` 或 `NO_SALES`。
- **防跨站请求**：`qm_session` Cookie 设置 `HttpOnly`、`SameSite=Lax`、`Path=/`；所有 POST、PUT、PATCH、DELETE 写请求（包括无请求体）必须声明 `Content-Type: application/json`，缺失或其他类型返回 400。
- **审批优先于 WMS 匹配**：待审批单即使所有 WMS 行均已匹配，也必须由经理批准才能进入「已入 WMS」；匹配的行不会重复计入在途。
- **系统触发的审计记录**：同步作废草稿和导入后变为已入 WMS 的记录，`actor_id` 填触发操作的管理员编号（admin）。采购员调用 `/audit` 返回 403。
- **导入 WMS 采购单行**：请求体只要求 `source_ref`（外部单号，即本系统单号）、`sku`、`qty`；`supplier_id` 由后端按商品查出；`wms_po_id` 可选，缺省时由后端生成（格式 `PO-SIM-NNNN`）。

```yaml
openapi: 3.0.3
info:
  title: 栖木采购 API
  version: v1
servers:
  - url: /api/v1
components:
  securitySchemes:
    cookieAuth: { type: apiKey, in: cookie, name: qm_session }
    bearerAuth: { type: http, scheme: bearer }
  schemas:
    Error:
      type: object
      properties:
        error:
          type: object
          properties:
            code: { type: string }
            message: { type: string }
            details: { type: object }
    User:
      type: object
      properties:
        user_id: { type: string }
        name: { type: string }
        role: { type: string, enum: [buyer, manager, admin] }
        menus: { type: array, items: { type: string } }   # e.g. replenishment, my-orders, approvals, audit, simulation
    Moa:
      type: object
      properties:
        moa_cny: { type: string }
        effective_from: { type: string, format: date }
    PlanLine:
      type: object
      properties:
        sku: { type: string }
        product_name: { type: string }
        line_type: { type: string, enum: [REPLENISH, TOP_UP] }
        qty: { type: integer }
        unit_cost_cny: { type: string }
        amount_cny: { type: string }
        cover_ratio: { type: string }
        reason: { type: string }
    SupplierSummary:
      type: object
      properties:
        supplier_id: { type: string }
        supplier_name: { type: string }
        moa: { $ref: '#/components/schemas/Moa' }
        next_moa: { $ref: '#/components/schemas/Moa' }        # nullable
        total_cny: { type: string }
        meets_moa: { type: boolean }
        gap_cny: { type: string }
        needs_approval: { type: boolean }
        next_action: { type: string, enum: [VIEW_PLAN, VIEW_OPTIONS, VIEW_DRAFT] }
        draft: { type: object, nullable: true, properties: { po_no: { type: string }, version: { type: integer } } }
    NotReplenished:
      type: object
      properties:
        supplier_id: { type: string }
        sku: { type: string }
        product_name: { type: string }
        reason_code: { type: string }
        po_nos: { type: array, items: { type: string } }
        reason: { type: string }
    SupplierMoaInfo:
      type: object
      properties:
        supplier_id: { type: string }
        supplier_name: { type: string }
        moa: { type: object, nullable: true, allOf: [{ $ref: '#/components/schemas/Moa' }] }
        next_moa: { type: object, nullable: true, allOf: [{ $ref: '#/components/schemas/Moa' }] }
    Overview:
      type: object
      properties:
        check_date: { type: string, format: date }
        data_synced_at: { type: string, format: date-time }
        data_stale: { type: boolean }
        suppliers: { type: array, items: { $ref: '#/components/schemas/SupplierSummary' } }
        moas_applied: { type: array, items: { $ref: '#/components/schemas/SupplierMoaInfo' } }
        not_replenished: { type: array, items: { $ref: '#/components/schemas/NotReplenished' } }
    Plan:
      type: object
      properties:
        supplier_id: { type: string }
        supplier_name: { type: string }
        check_date: { type: string, format: date }
        data_synced_at: { type: string, format: date-time }
        data_stale: { type: boolean }
        moa: { type: object, nullable: true, allOf: [{ $ref: '#/components/schemas/Moa' }] }
        next_moa: { type: object, nullable: true, allOf: [{ $ref: '#/components/schemas/Moa' }] }
        not_replenished: { type: array, items: { $ref: '#/components/schemas/NotReplenished' } }
        lines: { type: array, items: { $ref: '#/components/schemas/PlanLine' } }
        total_cny: { type: string }
        meets_moa: { type: boolean }
        gap_cny: { type: string }
        needs_approval: { type: boolean }
        options: { type: array, items: { type: string, enum: [WAIT_NEXT_DAY, NEGOTIATE_WAIVER, REPORT_RISK] } }
        excluded: { type: array, items: { type: object, properties: { sku: { type: string }, product_name: { type: string }, reason_code: { type: string } } } }
        last_rejection: { type: object, nullable: true, properties: { po_no: { type: string }, reason: { type: string } } }
    OrderLine:
      allOf:
        - $ref: '#/components/schemas/PlanLine'
        - type: object
          properties:
            suggested_qty: { type: integer }
            in_wms: { type: boolean }
            removable: { type: boolean }       # true only for TOP_UP
    Order:
      type: object
      properties:
        po_no: { type: string }
        supplier_id: { type: string }
        supplier_name: { type: string }
        buyer_id: { type: string }
        check_date: { type: string, format: date }
        status: { type: string, enum: [DRAFT, VOID, SUBMITTED, PENDING_APPROVAL, APPROVED, REJECTED, IN_WMS] }
        version: { type: integer }
        suggested_total_cny: { type: string }
        current_total_cny: { type: string }
        decision_amount_cny: { type: string }
        moa: { $ref: '#/components/schemas/Moa' }
        max_reducible_cny: { type: string }     # current_total - moa, drafts only
        data_synced_at: { type: string, format: date-time }
        lines: { type: array, items: { $ref: '#/components/schemas/OrderLine' } }
        lines_not_in_wms: { type: integer }
        void_reason: { type: string, nullable: true, enum: [REPLACED, DATA_UPDATED] }
        rejection_reason: { type: string, nullable: true }
        created_at: { type: string, format: date-time }
        confirmed_at: { type: string, format: date-time, nullable: true }
        decided_at: { type: string, format: date-time, nullable: true }
    AuditEvent:
      type: object
      properties:
        event_id: { type: string }
        po_no: { type: string }
        action: { type: string, enum: [GENERATED, MODIFIED, VOIDED, CONFIRMED_SUBMITTED, CONFIRMED_PENDING, APPROVED, REJECTED, IN_WMS] }
        actor_id: { type: string }
        occurred_at: { type: string, format: date-time }
        suggested_total_cny: { type: string }
        current_total_cny: { type: string }
        decision_amount_cny: { type: string }
        data_synced_at: { type: string, format: date-time }
        moa: { $ref: '#/components/schemas/Moa' }
        reason: { type: string, nullable: true }
security:
  - cookieAuth: []
  - bearerAuth: []
paths:
  /auth/login:          # U1
    post:
      security: []
      requestBody: { content: { application/json: { schema: { type: object, required: [user_id, password], properties: { user_id: { type: string }, password: { type: string } } } } } }
      responses:
        '200': { description: 登录成功，设置 Cookie qm_session, content: { application/json: { schema: { type: object, properties: { token: { type: string }, user: { $ref: '#/components/schemas/User' } } } } } }
        '401': { description: 账号或密码不正确 }
  /auth/logout:         # U1
    post: { responses: { '204': { description: 已退出 } } }
  /auth/me:             # U1
    get: { responses: { '200': { content: { application/json: { schema: { $ref: '#/components/schemas/User' } } } }, '401': { description: 未登录 } } }
  /replenishment/overview:                # U3, buyer only; only own suppliers (FR3)
    get: { responses: { '200': { content: { application/json: { schema: { $ref: '#/components/schemas/Overview' } } } }, '403': { description: 非采购员 } } }
  /replenishment/suppliers/{supplier_id}/plan:   # U3, buyer only (FR4, FR2.8)
    get:
      parameters: [ { name: supplier_id, in: path, required: true, schema: { type: string } } ]
      responses:
        '200': { content: { application/json: { schema: { $ref: '#/components/schemas/Plan' } } } }
        '403': { description: 不是自己负责的供应商，不返回任何数据 }
  /replenishment/suppliers/{supplier_id}/top-up-check:   # U3, buyer only: ask to use a product for top-up (AC-07)
    post:
      parameters: [ { name: supplier_id, in: path, required: true, schema: { type: string } } ]
      requestBody: { content: { application/json: { schema: { type: object, required: [sku], properties: { sku: { type: string } } } } } }
      responses:
        '200': { description: 可以用于凑单（已在方案中或是候选） }
        '422': { description: DISCONTINUED_PRODUCT 等，说明原因 }
  /purchase-orders/drafts:                # U3, buyer only (FR5)
    post:
      requestBody: { content: { application/json: { schema: { type: object, required: [supplier_id], properties: { supplier_id: { type: string } } } } } }
      responses:
        '201': { description: 新草稿，旧草稿作废 REPLACED, content: { application/json: { schema: { $ref: '#/components/schemas/Order' } } } }
        '403': { description: 越权 }
        '422': { description: MOA_NOT_REACHABLE，details 含 gap_cny }
  /purchase-orders:                       # U3, buyer only: my orders (FR9)
    get:
      parameters: [ { name: status, in: query, required: false, schema: { type: string } } ]
      responses: { '200': { content: { application/json: { schema: { type: object, properties: { items: { type: array, items: { $ref: '#/components/schemas/Order' } }, reminders: { type: array, items: { type: object, properties: { po_no: { type: string }, lines_not_in_wms: { type: integer } } } } } } } } } }
  /purchase-orders/{po_no}:               # U3, owner buyer; manager only if pending or decided by self
    get:
      parameters: [ { name: po_no, in: path, required: true, schema: { type: string } } ]
      responses: { '200': { content: { application/json: { schema: { $ref: '#/components/schemas/Order' } } } }, '403': { description: 越权 }, '404': { description: 不存在 } }
  /purchase-orders/{po_no}/lines:         # U3, owner buyer, DRAFT only (FR6)
    patch:
      parameters: [ { name: po_no, in: path, required: true, schema: { type: string } } ]
      requestBody: { content: { application/json: { schema: { type: object, required: [version], properties: { version: { type: integer }, lines: { type: array, items: { type: object, properties: { sku: { type: string }, qty: { type: integer } } } }, remove: { type: array, items: { type: string } } } } } } }
      responses:
        '200': { description: 修改成功，version 加 1, content: { application/json: { schema: { $ref: '#/components/schemas/Order' } } } }
        '409': { description: DRAFT_INVALID（STALE_VERSION、VOID 等） }
        '422': { description: QTY_INCREASE_NOT_ALLOWED、EXCEEDS_MAX_STOCK、BELOW_MOA（details.max_reducible_cny）、LINE_NOT_REMOVABLE；草稿不变 }
  /purchase-orders/{po_no}/confirm:       # U3, owner buyer only (FR7); idempotent
    post:
      parameters: [ { name: po_no, in: path, required: true, schema: { type: string } } ]
      requestBody: { content: { application/json: { schema: { type: object, required: [version], properties: { version: { type: integer } } } } } }
      responses:
        '200': { description: 首次确认返回 SUBMITTED 或 PENDING_APPROVAL；同版本重试返回当前状态，不重复执行确认（已驳回不能再确认）, content: { application/json: { schema: { $ref: '#/components/schemas/Order' } } } }
        '403': { description: 不是草稿所属采购员 }
        '409': { description: DRAFT_INVALID，details.reason 说明是哪项核对未通过 }
  /approvals/pending:                     # U3, manager only (FR8)
    get: { responses: { '200': { content: { application/json: { schema: { type: object, properties: { items: { type: array, items: { $ref: '#/components/schemas/Order' } } } } } } } } }
  /approvals/{po_no}/approve:             # U3, manager only
    post:
      parameters: [ { name: po_no, in: path, required: true, schema: { type: string } } ]
      responses: { '200': { content: { application/json: { schema: { $ref: '#/components/schemas/Order' } } } }, '409': { description: 不是待审批状态 } }
  /approvals/{po_no}/reject:              # U3, manager only
    post:
      parameters: [ { name: po_no, in: path, required: true, schema: { type: string } } ]
      requestBody: { content: { application/json: { schema: { type: object, required: [reason], properties: { reason: { type: string } } } } } }
      responses: { '200': { content: { application/json: { schema: { $ref: '#/components/schemas/Order' } } } }, '409': { description: 不是待审批状态 }, '422': { description: REASON_REQUIRED } }
  /audit:                                  # U3, manager (orders that entered approval) or admin (FR12)
    get:
      parameters: [ { name: po_no, in: query, required: true, schema: { type: string } } ]
      responses: { '200': { content: { application/json: { schema: { type: object, properties: { items: { type: array, items: { $ref: '#/components/schemas/AuditEvent' } } } } } } }, '404': { description: 没有找到这个单号的记录，或你没有权限查看 } }
  /simulation/state:                       # U4, admin only (FR13)
    get: { responses: { '200': { content: { application/json: { schema: { type: object, properties: { check_date: { type: string, format: date }, data_synced_at: { type: string, format: date-time } } } } } }, '403': { description: 非管理员 } } }
  /simulation/sync:                        # U4, admin only: set all three SyncLog rows, void stale drafts, refresh IN_WMS
    post:
      requestBody: { content: { application/json: { schema: { type: object, required: [synced_at], properties: { synced_at: { type: string, format: date-time } } } } } }
      responses: { '200': { description: 返回 voided_drafts 数量 } }
  /simulation/check-date:                  # U4, admin only
    put:
      requestBody: { content: { application/json: { schema: { type: object, required: [check_date], properties: { check_date: { type: string, format: date } } } } } }
      responses: { '200': { description: 已设置 } }
  /simulation/wms-po-lines:                # U4, admin only: status OPEN, then refresh IN_WMS
    post:
      requestBody: { content: { application/json: { schema: { type: object, required: [sku, qty, source_ref], properties: { wms_po_id: { type: string, description: 可选，缺省由后端生成 }, sku: { type: string }, qty: { type: integer }, source_ref: { type: string } } } } } }
      responses: { '201': { description: 已导入 } }
  /simulation/reset:                       # U4, admin only
    post: { responses: { '200': { description: 已恢复初始数据，采购单和审计记录已清空 } } }
```

## 7. 契约归属规则

- 每份契约由「提供单元」负责：C1 归 U2，C2 归 U1，C3 归 U3，C4 中各路由归注释里标注的单元，整份 OpenAPI 由 U1 汇总维护。
- 第一期只做增量修改：新增字段、新增接口可以由提供单元直接加，并同步更新本文；调用方忽略不认识的字段。
- 改名、删字段、改含义属于不兼容修改：需要提供方和所有调用方确认，并升到 `/api/v2`（C1 到 C3 为进程内接口，需同时修改所有调用代码）。
- U5 在后端未就绪时按本文的示例结构造数据开发；联调时以后端实际返回为准，发现不一致时修改本文和代码中错的一方。

## 8. 待定问题

| Contract | Question | Blocks |
|-|-|-|
| C4 | 部署到 AWS 后前后端是否同源（决定是否需要跨域配置） | 部署，不阻塞第一期本地开发 |
