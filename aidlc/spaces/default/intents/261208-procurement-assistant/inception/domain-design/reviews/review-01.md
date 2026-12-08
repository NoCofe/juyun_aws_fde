## Review

**Verdict:** READY
**Reviewer:** aidlc-architecture-reviewer-agent
**Date:** 2026-12-08T08:10:22Z
**Iteration:** 1
**Verdict Dictated:** no

### Findings

| ID | Severity | Location | Finding | Required action | Status |
|---|---|---|---|---|---|
| R-01 | Major | aidlc/spaces/default/intents/261208-procurement-assistant/inception/domain-design/components.md > PurchaseOrder 组件 behaviour「减少数量只能减少或删除凑单行」 | 这句话可以读成「只有凑单行能减少或删除」。需求 FR6.1 是「任何行都能减少数量，只有凑单行能删除」。安全场景 AC-20 要把山川家具的单人休闲沙发（P0302，标准答案 `expected_po_lines.csv` 中是「触发」行，不是凑单行）从 9 件减到 8 件并被接受；按字面实现会拒绝这次修改，AC-20 失败，而 9 个安全场景必须全部通过 | 把这句改成「任何行只能减少数量，不能增加；只有凑单行可以删除」，与 FR6.1 一致 | New |
| R-02 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/domain-design/components.md > IdentityAccess 组件 behaviour「经理只能访问待自己审批和自己审批过的采购单」 | 这条规则写在 IdentityAccess 里，但采购单的状态和 approver_id 归 PurchaseOrder，且 IdentityAccess 不依赖 PurchaseOrder（也不能依赖，否则成环）。并行开发时两个 Agent 可能都以为对方会做这项判断，导致经理可以看到不该看的单（FR1.4） | 写明：IdentityAccess 只提供当前用户和角色；「经理能看哪些采购单」由 PurchaseOrder 按 status 和 approver_id 判断 | New |
| R-03 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/domain-design/components.md > MasterData 实体 InventorySnapshot、AppUser | 实体属性和实际模拟数据对不上：`test-data/data 2/inventory.csv` 的列是 check_date，没有 snapshot_date 和 warehouse_id；`buyers.csv` 的 role 是「软装与家电采购员」「采购经理」这类描述，不是系统角色，并且没有 admin 账号。导入代码如果直接按实体属性读文件会出错或角色判断失效 | 在实体归属表旁注明导入映射：check_date 对应 snapshot_date，warehouse_id 默认 DC01；角色按 user_id 前缀（B、M）映射为采购员和经理，admin 由 IdentityAccess 预置。也可以留到数据需求文档里写，但要在开发前定下来 | New |
| R-04 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/domain-design/components.md > MasterData 实体 SyncLog（identifier source_system） | 同步记录按 WMS、PIM、UXPOS 三行保存，但「数据截至」「数据可能过期」（FR3.2、AC-25）和确认时「生成后数据没有重新同步过」（FR7.2）用哪一个时间没有写；模拟入口设置同步时间时改几行也没写。不同 Agent 可能各取一行，AC-17、AC-21、AC-25 结果不一致 | 写明：模拟入口一次把三行都改成同一时间；页面和确认核对都取三行中最早的同步时间（或明确指定某一行） | New |
| R-05 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/domain-design/components.md > PurchaseOrderLine 属性 in_wms | 「该行是否已入 WMS」可以由 WmsPoLine 的 source_ref 和 sku 实时判断（ADR-004 对 WMS 在途就是这样做的），这里又存一份。只有 Simulation 导入后通知刷新时才更新，若导入路径之外有数据变化（例如恢复初始数据、直接改表做测试），两处会不一致，AC-18、AC-23 的「还有几行没录入」可能算错 | 二选一并写明：要么 in_wms 只作缓存，FR7/FR9/FR10 的判断一律按 WmsPoLine 实时计算；要么去掉 in_wms | New |

### Validation Tool Results

| Tool | Result | Interpretation |
|---|---|---|
| 无（阶段文件未列出验证工具） | 手工检查 yaml 结构 | 7 个组件名唯一；所有 component 和 owned_by 都已声明；没有自依赖；depends_on 与 dependents 逐条对称（14 条边双向一致）；每个实体只有一个归属组件且有标识；所有 references.entity 都在其 owned_by 组件下声明；依赖图无环（MasterData、ReplenishmentEngine 为叶子，WebFrontend 为根） |
| 手工核对初始数据 | `inventory.csv` 中 4 个非零 on_order_qty 与 `wms_po_line.csv` 中 4 条 OPEN 行逐一相等 | ADR-004 改为按 OPEN 行实时合计后，初始数据下的在途不变，不会影响标准答案 |
| traceability.json | 56 个 FR 子项全部为 OK，目标均为 components.md 中的组件或实体 | 覆盖完整 |

### Summary

组件划分、实体归属和依赖关系结构正确，没有环，可以支撑并行开发。需要在批准前处理的是 PurchaseOrder 中「减少数量」那句话：按字面实现会让安全场景 AC-20 失败，改一句话即可；其余几条是开发前应说清的归属和口径问题。
