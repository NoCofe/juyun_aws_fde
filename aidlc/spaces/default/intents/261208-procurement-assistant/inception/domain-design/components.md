# 组件目录：栖木采购 第一期

> 依据：需求规格 `inception/requirements-analysis/requirements.md`（FR1–FR14、NFR1–NFR9）、团队实践 `inception/practices-discovery/team-practices.md`、本阶段问题文件 `domain-design-questions.md`（Q1–Q3）。架构决策见 `decisions.md`。
>
> 这里只定组件边界、实体归属和实体的属性名；字段类型和约束在后续阶段定。部署形态（单体或拆分）在单元拆分阶段定。

```yaml
components:
  - name: IdentityAccess
    summary: 账号密码登录、会话、角色，以及「谁能看哪些供应商」的权限判断
    behaviour: >
      账号密码登录，密码只保存哈希；会话过期后需重新登录；用户身份只取自会话，
      请求中携带的其他用户编号一律无效。角色有采购员、采购部经理、管理员三种。
      采购员只能访问负责采购员是自己的供应商；经理只能访问待自己审批和自己审批过的采购单；
      只有管理员能使用模拟入口。越权时返回「没有权限」，不返回任何业务数据。
    responsibilities:
      - 登录、退出、会话校验
      - 预置测试账号 B01、B02、M01、admin
      - 按角色和负责供应商做权限判断，供其他组件调用
    depends_on:
      - component: MasterData
        interaction: 读取供应商的负责采购员，判断采购员能否访问某家供应商
        style: sync
    dependents:
      - component: PurchaseOrder
        interaction: 每次查看方案、生成草稿、修改、确认、审批前做权限判断
      - component: Audit
        interaction: 查询审计记录前判断角色
      - component: Simulation
        interaction: 判断是否为管理员
      - component: WebFrontend
        interaction: 登录、退出、取得当前用户和菜单
    external_dependencies:
      - name: 关系数据库（本地 SQLite，部署时 RDS MySQL）
        kind: database
        purpose: 保存用户和会话
    entities:
      - name: AppUser
        identifier: user_id
        attributes: [user_id, name, role, password_hash, active]
      - name: Session
        identifier: session_id
        attributes: [session_id, user_id, created_at, expires_at]
        references:
          - entity: AppUser
            owned_by: IdentityAccess
            relationship: 每个会话属于一个用户

  - name: MasterData
    summary: 模拟数据仓库：商品、供应商、起订额、库存、销量、WMS 采购单行、同步记录和检查日
    behaviour: >
      对业务只读，对应业务文档 9.1 节的表；只有模拟入口能修改其中的同步时间、检查日和 WMS 采购单行，
      并能整体恢复到初始数据。WMS 在途数量按 WMS 采购单行中状态为 OPEN 的数量按商品实时合计，
      不使用库存快照中的在途字段。检查日不随数据同步时间自动改变。
    responsibilities:
      - 提供补货计算需要的商品、库存、销量、起订额数据
      - 按商品汇总 WMS 在途（OPEN 行）
      - 按外部单号和商品查询 WMS 采购单行，供判断「已入 WMS」
      - 提供数据同步时间和检查日
      - 导入初始模拟数据、恢复初始数据
    depends_on: []
    dependents:
      - component: IdentityAccess
        interaction: 读取供应商的负责采购员
      - component: PurchaseOrder
        interaction: 读取计算所需数据、WMS 在途、WMS 采购单行、同步时间和检查日
      - component: Simulation
        interaction: 修改同步时间和检查日、导入 WMS 采购单行、恢复初始数据
    external_dependencies:
      - name: 关系数据库（本地 SQLite，部署时 RDS MySQL）
        kind: database
        purpose: 保存模拟数据仓库的各张表
      - name: 初始模拟数据文件（CSV）
        kind: other
        purpose: 导入和恢复初始数据
    entities:
      - name: Product
        identifier: sku
        attributes: [sku, product_name, supplier_id, status, unit_cost_cny]
        references:
          - entity: Supplier
            owned_by: MasterData
            relationship: 每个商品属于一家供应商
      - name: Supplier
        identifier: supplier_id
        attributes: [supplier_id, supplier_name, category, buyer_id]
        references:
          - entity: AppUser
            owned_by: IdentityAccess
            relationship: 每家供应商有一名负责采购员
      - name: SupplierMoa
        identifier: supplier_id + effective_from
        attributes: [supplier_id, moa_cny, effective_from, updated_by]
        references:
          - entity: Supplier
            owned_by: MasterData
            relationship: 每家供应商有多条按生效日期区分的起订额
      - name: InventorySnapshot
        identifier: snapshot_date + sku
        attributes: [snapshot_date, sku, warehouse_id, min_qty, max_qty, on_hand_qty, on_order_qty]
        references:
          - entity: Product
            owned_by: MasterData
            relationship: 每个商品在每个快照日有一条库存
      - name: WmsPoLine
        identifier: wms_po_id + sku
        attributes: [wms_po_id, supplier_id, sku, qty, status, source_ref]
        references:
          - entity: Product
            owned_by: MasterData
            relationship: 每行对应一个商品
      - name: Sales28d
        identifier: sku
        attributes: [sku, period, qty_sold_28d]
        references:
          - entity: Product
            owned_by: MasterData
            relationship: 每个商品一条近 28 天销量
      - name: SyncLog
        identifier: source_system
        attributes: [source_system, synced_at]
      - name: CheckDate
        identifier: id
        attributes: [id, check_date]

  - name: ReplenishmentEngine
    summary: 纯计算：按 R-01 到 R-09 和 R-14、R-15 算出每家供应商的补货方案
    behaviour: >
      输入一家或多家供应商的商品、库存、WMS 在途、本系统在途、销量、起订额和检查日，输出方案，不读写任何存储。
      在途 = WMS 在途 + 本系统已提交、待审批、已批准且尚未出现在 WMS 的行数量。
      现有 + 在途 ≤ 最低库存且在售时补货，补货量 = 最高 − 现有 − 在途；起订额取生效日期不晚于检查日的最新一条；
      不够时从同一供应商候选（在售、当天不补、补货空间大于 0、近 28 天有销量）中按覆盖率（四舍五入 4 位）升序、
      销量降序、商品编码升序逐个加量，每个加补货空间和补足差额所需件数（向上取整）中较小的一个，凑够即停；
      候选加满仍不够时给出差额和三个选项，不出方案。停产商品不补也不凑。金额用精确小数。
      每行给出类型（补货对应标准答案的「触发」、凑单）和理由。同样输入输出完全相同。
    responsibilities:
      - 补货判断和补货量
      - 起订额选取（含下一条未生效起订额的展示信息）
      - 凑单候选、排序、加量
      - 凑不够时的差额和三个选项
      - 每行的类型和理由
      - 不补货商品的原因（在途足够、已有本系统采购单在途、停产）
    depends_on: []
    dependents:
      - component: PurchaseOrder
        interaction: 传入数据，取得今日补货总览和某家供应商的方案
    external_dependencies: []
    entities: []

  - name: PurchaseOrder
    summary: 今日补货总览和方案的对外入口，以及采购单从草稿到已入 WMS 的全部流程
    behaviour: >
      组织数据调用补货计算，给出今日补货总览和方案；生成草稿时固定最初建议合计，版本从 1 开始，
      同一采购员、同一供应商、同一检查日只有一张有效草稿，再次生成时旧草稿作废（被新草稿替换）。
      减少数量只能减少或删除凑单行，改完合计须仍达到起订额，否则拒绝并给出最多还能减少的金额（当前合计 − 起订额）；
      每改一次版本加 1。判定金额取最初建议合计与当前合计中较高的一个。本人确认时只核对 R-13 的 6 项，
      不满足就提示重新生成；判定金额不超过 50,000 元为已提交，超过为待审批；重复确认只算一次。
      经理批准为已批准，驳回须写原因，为已驳回。已提交、待审批、已批准且未进 WMS 的行算本系统在途；
      导入 WMS 行或同步后，所有行都出现在 WMS（外部单号等于单号且商品相同）的单变为已入 WMS。
      同步到新的一天时作废前一天未确认的草稿（数据已更新）。每个状态变化都写审计。
    responsibilities:
      - 今日补货总览、供应商方案（含不补货原因、数据时点、数据可能过期提示）
      - 单号生成（QM-YYYYMMDD-NNNN）
      - 草稿生成、作废、减少数量、版本
      - 本人确认、经理批准和驳回
      - 本系统在途的计算输入
      - 已入 WMS 状态更新
      - 我的采购单、待审批列表、提醒未录入 WMS
      - 拦截停产、增加数量、超过最高库存、绕过本人确认
    depends_on:
      - component: IdentityAccess
        interaction: 每次操作前判断当前用户能否访问这家供应商或这张单
        style: sync
      - component: MasterData
        interaction: 读取计算数据、WMS 在途和 WMS 采购单行、同步时间和检查日
        style: sync
      - component: ReplenishmentEngine
        interaction: 计算今日补货总览和方案
        style: sync
      - component: Audit
        interaction: 写入每次生成、修改、作废、确认、批准、驳回、入 WMS 的记录
        style: sync
    dependents:
      - component: Simulation
        interaction: 同步后作废前一天草稿、导入 WMS 行后刷新已入 WMS 状态、恢复初始数据时清空采购单
      - component: WebFrontend
        interaction: 今日补货、方案、草稿、确认、我的采购单、待审批、审批
    external_dependencies:
      - name: 关系数据库（本地 SQLite，部署时 RDS MySQL）
        kind: database
        purpose: 保存采购单、明细和单号序列
    entities:
      - name: PurchaseOrder
        identifier: po_no
        attributes: [po_no, supplier_id, buyer_id, check_date, status, version, suggested_total, current_total, decision_amount, moa_cny, moa_effective_from, data_synced_at, created_at, confirmed_at, approver_id, decided_at, rejection_reason, void_reason]
        references:
          - entity: Supplier
            owned_by: MasterData
            relationship: 每张采购单属于一家供应商
          - entity: AppUser
            owned_by: IdentityAccess
            relationship: 每张采购单属于一名采购员，审批时记录一名经理
      - name: PurchaseOrderLine
        identifier: po_no + sku
        attributes: [po_no, sku, line_type, suggested_qty, qty, unit_cost_cny, amount_cny, cover_ratio, reason, in_wms]
        references:
          - entity: PurchaseOrder
            owned_by: PurchaseOrder
            relationship: 每行属于一张采购单
          - entity: Product
            owned_by: MasterData
            relationship: 每行对应一个商品
      - name: PoNumberSequence
        identifier: check_date
        attributes: [check_date, last_seq]

  - name: Audit
    summary: 记录和查询每张采购单的操作
    behaviour: >
      只追加，不修改。每条记录包含单号、操作、操作人、时间、建议合计、当前合计、判定金额、数据同步时间、
      起订额与生效日期、原因。查询按单号：经理只能查到进入过审批的单（以审计中出现过进入待审批的记录为准），
      管理员可查所有单；查不到时返回「没有找到这个单号的记录，或你没有权限查看」。
    responsibilities:
      - 写入审计记录
      - 按单号查询审计记录并按角色限定范围
      - 恢复初始数据时清空
    depends_on:
      - component: IdentityAccess
        interaction: 查询前取得当前用户角色
        style: sync
    dependents:
      - component: PurchaseOrder
        interaction: 写入操作记录
      - component: Simulation
        interaction: 恢复初始数据时清空审计记录
      - component: WebFrontend
        interaction: 审计记录页查询
    external_dependencies:
      - name: 关系数据库（本地 SQLite，部署时 RDS MySQL）
        kind: database
        purpose: 保存审计记录
    entities:
      - name: AuditEvent
        identifier: event_id
        attributes: [event_id, po_no, action, actor_id, occurred_at, suggested_total, current_total, decision_amount, data_synced_at, moa_cny, moa_effective_from, reason]
        references:
          - entity: PurchaseOrder
            owned_by: PurchaseOrder
            relationship: 每条记录关于一张采购单
          - entity: AppUser
            owned_by: IdentityAccess
            relationship: 每条记录有一名操作人

  - name: Simulation
    summary: 管理员模拟入口：设置同步时间和检查日、导入 WMS 采购单行、恢复初始数据
    behaviour: >
      只有管理员能用。设置数据同步时间（模拟次日 06:00 同步或数据过期）后，通知采购单组件作废前一天未确认的草稿；
      导入 WMS 采购单行（状态 OPEN、带供应商、外部单号填本系统单号）后，通知采购单组件刷新已入 WMS 状态；
      恢复初始数据会清空采购单和审计记录，并把模拟数据仓库恢复到初始状态，执行前需要确认。
    responsibilities:
      - 设置数据同步时间和检查日
      - 导入 WMS 采购单行
      - 恢复初始数据
    depends_on:
      - component: IdentityAccess
        interaction: 判断是否为管理员
        style: sync
      - component: MasterData
        interaction: 修改同步时间和检查日、写入 WMS 采购单行、恢复初始数据
        style: sync
      - component: PurchaseOrder
        interaction: 同步后作废前一天草稿、导入后刷新已入 WMS、恢复时清空采购单
        style: sync
      - component: Audit
        interaction: 恢复初始数据时清空审计记录
        style: sync
    dependents:
      - component: WebFrontend
        interaction: 模拟入口页面
    external_dependencies: []
    entities: []

  - name: WebFrontend
    summary: 宜家风格的 Web 页面 S0 到 S7，只调用后端接口
    behaviour: >
      不包含业务规则，所有计算、权限和拦截以后端结果为准；前端校验只做提示。按角色显示菜单；
      每个页面有加载、空、错误、没有权限状态；状态同时用文字和图标表示；只有中文；支持 1280px 以上桌面浏览器。
    responsibilities:
      - 登录页和顶栏导航
      - 今日补货、凑单方案、草稿、我的采购单、待审批和审批详情、审计记录、模拟入口页面
    depends_on:
      - component: IdentityAccess
        interaction: 登录、退出、取得当前用户
        style: sync
      - component: PurchaseOrder
        interaction: 补货、方案、草稿、确认、采购单列表、审批
        style: sync
      - component: Audit
        interaction: 查询审计记录
        style: sync
      - component: Simulation
        interaction: 模拟同步、导入 WMS 行、恢复初始数据
        style: sync
    dependents: []
    external_dependencies: []
    entities: []
```

## 组件关系图

```mermaid
graph TD
    WebFrontend -->|"登录、当前用户"| IdentityAccess
    WebFrontend -->|"补货、草稿、确认、审批"| PurchaseOrder
    WebFrontend -->|"查询审计"| Audit
    WebFrontend -->|"模拟操作"| Simulation
    PurchaseOrder -->|"权限判断"| IdentityAccess
    PurchaseOrder -->|"读取数据"| MasterData
    PurchaseOrder -->|"计算方案"| ReplenishmentEngine
    PurchaseOrder -->|"写审计"| Audit
    Simulation -->|"判断管理员"| IdentityAccess
    Simulation -->|"改同步时间、导入、恢复"| MasterData
    Simulation -->|"作废草稿、刷新入 WMS、清空"| PurchaseOrder
    Simulation -->|"清空审计"| Audit
    Audit -->|"取得角色"| IdentityAccess
    IdentityAccess -->|"读取负责采购员"| MasterData
```

<!-- Text fallback: Web 前端调用账号与权限、采购单、审计、模拟入口。采购单调用账号与权限、主数据、补货计算、审计。模拟入口调用账号与权限、主数据、采购单、审计。审计调用账号与权限。账号与权限读取主数据。补货计算和主数据不调用其他组件。依赖关系没有环。 -->

## 组件汇总

| Component | Purpose | Depends On | Dependents | Entities Owned |
|-|-|-|-|-|
| IdentityAccess | 登录、会话、角色、访问权限判断 | MasterData | PurchaseOrder、Audit、Simulation、WebFrontend | AppUser、Session |
| MasterData | 模拟数据仓库，只读；WMS 在途按 OPEN 行合计 | — | IdentityAccess、PurchaseOrder、Simulation | Product、Supplier、SupplierMoa、InventorySnapshot、WmsPoLine、Sales28d、SyncLog、CheckDate |
| ReplenishmentEngine | 纯计算补货和凑单方案 | — | PurchaseOrder | — |
| PurchaseOrder | 补货总览入口和采购单全流程 | IdentityAccess、MasterData、ReplenishmentEngine、Audit | Simulation、WebFrontend | PurchaseOrder、PurchaseOrderLine、PoNumberSequence |
| Audit | 记录和查询采购单操作 | IdentityAccess | PurchaseOrder、Simulation、WebFrontend | AuditEvent |
| Simulation | 管理员模拟同步、导入 WMS 行、恢复初始数据 | IdentityAccess、MasterData、PurchaseOrder、Audit | WebFrontend | — |
| WebFrontend | 宜家风格页面，只调用接口 | IdentityAccess、PurchaseOrder、Audit、Simulation | — | — |

## 实体归属

| Entity | Owning Component | Identifier | Attributes | References |
|-|-|-|-|-|
| AppUser | IdentityAccess | user_id | user_id、name、role、password_hash、active | — |
| Session | IdentityAccess | session_id | session_id、user_id、created_at、expires_at | AppUser |
| Product | MasterData | sku | sku、product_name、supplier_id、status、unit_cost_cny | Supplier |
| Supplier | MasterData | supplier_id | supplier_id、supplier_name、category、buyer_id | AppUser（负责采购员） |
| SupplierMoa | MasterData | supplier_id + effective_from | supplier_id、moa_cny、effective_from、updated_by | Supplier |
| InventorySnapshot | MasterData | snapshot_date + sku | snapshot_date、sku、warehouse_id、min_qty、max_qty、on_hand_qty、on_order_qty | Product |
| WmsPoLine | MasterData | wms_po_id + sku | wms_po_id、supplier_id、sku、qty、status、source_ref | Product |
| Sales28d | MasterData | sku | sku、period、qty_sold_28d | Product |
| SyncLog | MasterData | source_system | source_system、synced_at | — |
| CheckDate | MasterData | id | id、check_date | — |
| PurchaseOrder | PurchaseOrder | po_no | po_no、supplier_id、buyer_id、check_date、status、version、suggested_total、current_total、decision_amount、moa_cny、moa_effective_from、data_synced_at、created_at、confirmed_at、approver_id、decided_at、rejection_reason、void_reason | Supplier、AppUser |
| PurchaseOrderLine | PurchaseOrder | po_no + sku | po_no、sku、line_type、suggested_qty、qty、unit_cost_cny、amount_cny、cover_ratio、reason、in_wms | PurchaseOrder、Product |
| PoNumberSequence | PurchaseOrder | check_date | check_date、last_seq | — |
| AuditEvent | Audit | event_id | event_id、po_no、action、actor_id、occurred_at、suggested_total、current_total、decision_amount、data_synced_at、moa_cny、moa_effective_from、reason | PurchaseOrder、AppUser |

## 外部依赖

| Component | Dependency | Kind | Purpose |
|-|-|-|-|
| IdentityAccess | 关系数据库（本地 SQLite，部署时 RDS MySQL） | database | 用户和会话 |
| MasterData | 关系数据库（本地 SQLite，部署时 RDS MySQL） | database | 模拟数据仓库 |
| MasterData | 初始模拟数据文件（CSV） | other | 导入和恢复初始数据 |
| PurchaseOrder | 关系数据库（本地 SQLite，部署时 RDS MySQL） | database | 采购单、明细、单号序列 |
| Audit | 关系数据库（本地 SQLite，部署时 RDS MySQL） | database | 审计记录 |

## 拆分理由

| Component | 为什么单独成为组件 |
|-|-|
| IdentityAccess | 独立的安全关注点；所有后端组件都要用同一套权限判断；第二期的助手和 MCP 也要按登录身份限定数据 |
| MasterData | 数据来源独立（模拟业务系统的数据仓库），对业务只读，变化节奏由同步决定；以后换成真实数据源只动这一块 |
| ReplenishmentEngine | 规则最多、最容易算错的部分；不读写存储，能直接用标准答案做单元测试；第二期的助手同样调用它 |
| PurchaseOrder | 独立的数据归属（采购单和明细）和状态机，变化最频繁 |
| Audit | 只追加的记录，生命周期和权限范围与采购单不同 |
| Simulation | 只给管理员和测试用，不属于正式业务；单独一块，避免模拟能力混进业务代码 |
| WebFrontend | 不同技术栈（Next.js），只做展示，第二期在它上面加聊天窗口 |

**Alternatives Rejected**：4 个组件的拆法（把补货计算并进采购单、把审计和模拟入口并进主数据）。合并后补货计算不能独立对照标准答案测试，模拟能力会混进主数据的只读逻辑，并行开发时多个 Agent 也更容易改到同一块代码。用户在 Q1 选择了 7 个组件。

## 数据库与在途口径

- 本地开发和验收用 SQLite，数据访问统一走 ORM 和迁移脚本；部署到 AWS 时换成 RDS MySQL，只改连接配置，部署后再对 MySQL 跑一遍验收（Q2，ADR-003）。
- WMS 在途按 WMS 采购单行中状态为 OPEN 的数量按商品实时合计，不用库存快照中的在途字段；模拟导入的 WMS 行带供应商、状态 OPEN，外部单号填本系统单号（Q3，ADR-004）。
