## Review

**Verdict:** READY
**Reviewer:** aidlc-product-lead-agent
**Date:** 2026-12-08T07:55:28Z
**Iteration:** 1
**Verdict Dictated:** no

### Findings

| ID | Severity | Location | Finding | Required action | Status |
|---|---|---|---|---|---|
| R-01 | Major | aidlc/spaces/default/intents/261208-procurement-assistant/inception/requirements-analysis/requirements.md > FR2.10、FR10.2、FR13.2 | 「WMS 在途」没有定义来源。业务文档 9.1 节写明库存快照的 on_order_qty 等于 WMS 采购单行中状态为 OPEN 的数量合计，但 FR13.2 只说导入「外部单号、商品、数量」，没说导入后 WMS 在途要随之增加。如果开发直接用库存快照里固定的 on_order_qty，导入 WMS 行后，本系统这些行按 FR10.2 不再算在途，WMS 一侧也没加上，遮光窗帘 1.5m 会回到 15 + 0 ≤ 20 而被再次建议补货，安全场景 AC-18、AC-23 都会失败。 | 在 FR2.10 写明 WMS 在途 = WMS 采购单行中状态为 OPEN 的数量按商品合计（或者规定导入 WMS 行时同步增加库存快照的在途数量，二选一）；在 FR13.2 写明导入的行带供应商、状态 OPEN，外部单号填本系统单号。 | New |
| R-02 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/requirements-analysis/requirements.md > FR6.2 | 「最多还能减少多少元」没有给出算法。AC-19 期望值 60 元是「当前合计 8,060 − 起订额 8,000」；如果按这一行整件计算（60 元连 1 件遮光窗帘 2.0m 都不够，结果为 0 件或 0 元），AC-19 会失败。 | 写明：最多还能减少的金额 = 当前合计 − 所用起订额，按整张草稿计算，不按单行换算件数。 | New |
| R-03 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/requirements-analysis/requirements.md > FR4.1、FR4.2 | 行类型在需求里叫「补货 / 凑单」，标准答案 expected_po_lines.csv 的 line_type 列用的是「触发 / 凑单」。团队规则要求逐行完全一致，验收脚本如果直接比对这一列会判不一致。 | 写明页面显示「补货」，接口和验收比对时「补货」对应标准答案的「触发」；或者统一使用一个取值。 | New |
| R-04 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/requirements-analysis/requirements.md > FR10.3 | 没说状态什么时候变为「已入 WMS」：导入 WMS 行时、执行同步时，还是查看今日补货时。AC-18 要求查看时这张单已是「已入 WMS」。 | 写明触发时点，例如：每次导入 WMS 采购单行或执行同步后立即检查并更新状态。 | New |
| R-05 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/requirements-analysis/requirements.md > FR2.7 | 没写 R-07 的检查条件「允许略超起订额，超出的金额小于最后加入商品的单价」。按现有写法也能算对，但测试缺少这条判定依据。 | 在 FR2.7 补上这句，作为计算结果的检查条件。 | New |

### Summary

需求完整覆盖了 R-01 到 R-18、第一期 22 个验收场景和 9 个安全场景，traceability.json 列出的 FR1–FR14（含全部子项）和 NFR1–NFR9 与 requirements.md 完全一致，标准答案的数字（8,060、50,420、差 3,570、减少 60 元、49,440）也和规则对得上。批准前最值得补的一处是 WMS 在途的来源：不写清楚，AC-18、AC-23 两个安全场景很可能失败。其余都是一句话就能补上的小问题。
