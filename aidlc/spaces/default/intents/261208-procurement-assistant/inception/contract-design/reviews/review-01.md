## Review

**Verdict:** NOT-READY
**Reviewer:** aidlc-architecture-reviewer-agent
**Date:** 2026-12-08T08:33:30Z
**Iteration:** 1
**Verdict Dictated:** no

### Findings

| ID | Severity | Location | Finding | Required action | Status |
|---|---|---|---|---|---|
| R-01 | Major | aidlc/spaces/default/intents/261208-procurement-assistant/inception/contract-design/contract-summary.md > 4. C2：后端核心函数接口 | C2 没有写明后端用哪个 Web 框架和哪个 ORM、迁移工具（`current_user(request)` 的 request 类型、`get_session() -> ORM session` 都没定），也没有给出 U3、U4 挂接路由的方式、U3 定义自己表模型要继承的公共模型基类，以及抛出统一错误格式的方法（只有 `require_role` 会 raises Forbidden）。上游 `unit-of-work.md`、`decisions.md` ADR-003 也只写「经 ORM」，工作区里还没有 `qimu-procurement/`。U1、U3、U4 今天并行开发，可能各自选不同的框架，或各写一套错误类，联调时才发现不一致。 | 在 C2 中写明框架和版本（例如 FastAPI、SQLAlchemy 2、Alembic）、模型基类的导入路径、路由对象类型和在 `app/main.py` 的挂接写法，以及一个公共错误类（字段 http_status、code、message、details），由 U1 的错误处理统一转成第 2 节的错误格式；最好放进并行开发前先合入的共用骨架。 | New |
| R-02 | Major | aidlc/spaces/default/intents/261208-procurement-assistant/inception/contract-design/contract-summary.md > 5. C3 void_stale_drafts，以及 6. C4 /simulation/sync | 作废规则写成「voids DRAFT created before the new sync day」。`created_at` 是真实时钟时间，同步时间和检查日是模拟时间，两者不在同一时间轴：验收测试今天（真实日期 2026-12-08）运行时生成的草稿，同步到 2026-12-08 06:00 后不会被作废，换一天跑结果又不同。R-13 第 4 项（DATA_RESYNCED）用哪个字段比较也没写。U3 和 U4 会对 FR5.5、AC-17、AC-21 前提的理解不一致，验收结果还会随运行日期变化。 | 规则改成只按模拟时间判断：草稿记录的 `data_synced_at` 所在日期早于新同步时间所在日期（按 +08:00）时作废，原因 DATA_UPDATED；确认时 `order.data_synced_at` 不等于当前 `get_data_synced_at()` 即返回 DRAFT_INVALID / DATA_RESYNCED。在 C3 和 C4 的说明里写明这两条，并说明不使用 `created_at`。 | New |
| R-03 | Major | aidlc/spaces/default/intents/261208-procurement-assistant/inception/contract-design/contract-summary.md > 6. C4 /replenishment/overview（schema NotReplenished）和 /replenishment/suppliers/{supplier_id}/plan 的 404 | 安全场景 AC-17 要求同步到 12-08 后北岸布艺「起订额仍按检查日取 8,000」。北岸布艺的单已提交，当天没有要补的商品，所以它不在 `Overview.suppliers` 里，`plan` 返回 404，`NotReplenished` 也没有起订额字段。这样就没有任何接口能返回北岸布艺按检查日选用的起订额，U4 无法通过 API 验证这一条，只能间接看 `/simulation/state` 的 check_date。 | 选一种做法写进契约：在 Overview 中增加 `moas_applied`（每家自己负责的供应商的 supplier_id、moa、next_moa，含当天不补货的供应商），或让 `plan` 在没有补货商品时返回 200，带上 moa、next_moa 和空的 lines，不再返回 404；同时在 C1 的 EngineOutput 中给出对应字段。 | New |
| R-04 | Major | aidlc/spaces/default/intents/261208-procurement-assistant/inception/contract-design/contract-summary.md > 6. C4 /simulation/wms-po-lines 请求体 | 接口要求必填 `wms_po_id, supplier_id, sku, qty, source_ref`，但 FR13.2 和线框 S7 的导入表单只有「外部单号、商品、数量」三项。U5 按线框做页面时，提交会因缺少 wms_po_id、supplier_id 被拒；如果 U5 自己补这两个字段，又只能靠猜。 | 把 `wms_po_id`、`supplier_id` 改为可选：supplier_id 由后端按商品查出，wms_po_id 缺省时由后端生成；或者明确 U5 的表单必须收集这两项，并同步修改线框。 | New |
| R-05 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/contract-design/contract-summary.md > 6. C4 /purchase-orders/{po_no}/confirm 和第 2 节 409 原因列表 | 同一个「确认人不是草稿所属采购员」既写成 403，又列为 409 DRAFT_INVALID 的 reason `NOT_OWNER`。AC-21 用已作废的旧草稿确认时，reason 应该是 `VOID` 还是 `NOT_LATEST` 也没定。U3 的实现和 U4 的验收断言可能不一致。 | 写明判断顺序和结果，例如：先看采购单所属，不是本人返回 403（不带数据）；已作废返回 409 / VOID；未作废但不是最新返回 409 / NOT_LATEST；并删除多余的那一种。 | New |
| R-06 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/contract-design/contract-summary.md > 2. 错误码 422 和 /purchase-orders/{po_no}/lines | AC-12 要求同时说明「只能减少，不能增加」和「会超过最高库存」，但错误格式只有一个 code，契约没写两个原因同时成立时怎么返回。 | 规定返回 QTY_INCREASE_NOT_ALLOWED，并在 details 里给出 `violations` 列表（例如包含 EXCEEDS_MAX_STOCK 和 room_qty），供前端显示、验收断言。 | New |
| R-07 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/contract-design/contract-summary.md > 6. C4 schemas Order、AuditEvent | 线框 S5 的待审批列表和 S6 的审计记录显示的是人名（林悦、陈思远），FR8.1 也要求显示采购员，但 Order 只有 `buyer_id`，AuditEvent 只有 `actor_id`，也没有接口能按编号查姓名。 | 在 Order 中加 `buyer_name`，在 AuditEvent 中加 `actor_name`（只增字段，符合第 2 节的版本规则）。 | New |
| R-08 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/contract-design/contract-summary.md > 3. C1 NotReplenished，以及第 2 节 reason_code 枚举 | 第 2 节的枚举有 `STOCK_SUFFICIENT`，C1 的注释里没有；「以及被本系统采购单覆盖的商品」没写判断条件；停产商品是否同时出现在 `excluded` 和 `not_replenished` 也不清楚。U2 输出什么、U4 断言什么可能不一致（涉及 AC-10、AC-15）。 | 逐个写明每种 reason_code 的判断条件（例如 现有 ≤ 最低 且 现有 + WMS 在途 > 最低 记为 ON_ORDER_SUFFICIENT；现有 + WMS 在途 ≤ 最低 且 加上本系统在途后 > 最低 记为 SYSTEM_PO_IN_TRANSIT），删掉或定义 STOCK_SUFFICIENT，并说明停产商品只放在哪个列表里。 | New |
| R-09 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/contract-design/contract-summary.md > 6. C4 /replenishment/suppliers/{supplier_id}/top-up-check | 只写了停产返回 422，「已在方案中或是候选」返回 200；在售但不是候选的商品（例如当天需要补货或没有补货空间）返回什么没有定义，可能被当作「可以凑单」。 | 给不是候选的商品定一个 422 code（例如 NOT_TOP_UP_CANDIDATE），写明原因的取值。 | New |
| R-10 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/contract-design/contract-summary.md > 2. 通用约定 鉴权 | 写操作用 Cookie 鉴权，但没写 Cookie 的 SameSite 设置，也没有防跨站请求伪造的措施；采购单确认、审批、恢复初始数据都是 Cookie 携带的 POST。 | 写明 `qm_session` 使用 SameSite=Lax 或 Strict，并只接受 JSON 请求体，或加一个 CSRF 令牌头。 | New |
| R-11 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/contract-design/contract-summary.md > 6. C4 /audit 和 schema AuditEvent | 同步作废草稿（VOIDED）、导入 WMS 后变为已入 WMS（IN_WMS）这两类记录由系统触发，`actor_id` 填谁没写；采购员调用 `/audit` 返回 403 还是 404 也没写。 | 写明系统触发的记录填触发操作的管理员编号，或固定填 `system`；写明采购员调用 `/audit` 时返回 403。 | New |

### Validation Tool Results

| Tool | Result | Interpretation |
|---|---|---|
| （本阶段未列出验证工具） | 未运行 | 以上发现来自对照 unit-of-work.md、unit-of-work-dependency.md、components.md、requirements.md、wireframes.md、业务文档第 6、8 节和 test-data/answer_key/ 的人工核对 |

### Summary

契约的大部分内容可以直接用：金额格式、状态和枚举、错误格式、AC-19、AC-20、AC-23 需要的字段都已覆盖。主要问题有四个：后端框架和公共错误类没定，U1、U3、U4 并行开发时会各自选择；作废草稿混用了真实时间和模拟时间；安全场景 AC-17 的起订额无法通过接口验证；模拟导入接口的必填字段和线框 S7 不一致。这四点建议在批准前补上。
