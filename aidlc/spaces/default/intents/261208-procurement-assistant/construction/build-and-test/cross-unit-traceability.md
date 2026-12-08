# 跨单元追溯：栖木采购系统一期

来源：`aidlc engine sensor-traceability --stage build-and-test` 的输出（2026-12-08）。

## 结论：未通过（有 19 个需求没有单元记录）

没有记录的需求都属于 U3 采购单和 U4 模拟验收。这两个单元由团队在 `phase1-completion` 分支上开发，工作流中的代码生成已跳过，所以没有它们的 `traceability.json`。下表「代码位置（人工核对）」一列是我按代码和验收测试核对的位置，不是工具记录的结果。

## 已有单元记录的需求

| 需求 | 单元和文件 |
|-|-|
| FR1.1 | U1 `app/identity/api.py`；U5 `features/auth/LoginForm.tsx` |
| FR1.2 | U5 `components/TopNav.tsx` |
| FR1.3、FR1.5、FR11.2 | U1 `app/identity/service.py` |
| FR1.6 | U1 `app/identity/deps.py` |
| FR2.1、FR2.2、FR2.4、FR2.9、FR2.10 | U2 `app/engine/rules.py` |
| FR2.3、FR2.5–FR2.8 | U2 `app/engine/planner.py` |
| FR2.11、FR4.2 | U2 `tests/engine/test_planner.py` |
| FR3.1 | U5 `features/replenishment/OverviewView.tsx` |
| FR3.2 | U5 `features/replenishment/DataFreshness.tsx` |
| FR3.3 | U2 `app/engine/planner.py`；U5 `features/replenishment/NotReplenishedList.tsx` |
| FR3.4 | U2 `app/engine/rules.py`；U5 `features/replenishment/MoaText.tsx` |
| FR4.1 | U2 `app/engine/planner.py`；U5 `features/replenishment/PlanView.tsx` |
| FR4.3、FR5.1、FR5.2 | U5 `features/replenishment/PlanView.tsx` |
| FR5.6、FR9.1、FR9.2 | U5 `features/orders/MyOrdersView.tsx` |
| FR6.1 | U5 `features/orders/QtyInput.tsx` |
| FR6.2 | U5 `features/orders/DraftEditor.tsx` |
| FR7.1、FR7.3 | U5 `features/orders/ConfirmDialog.tsx` |
| FR8.1 | U5 `features/approvals/PendingApprovalsView.tsx` |
| FR8.2 | U5 `features/approvals/ApprovalDetailView.tsx` |
| FR10.2 | U1 `app/masterdata/service.py` |
| FR10.4 | U1 `app/masterdata/service.py`；U2 `app/engine/rules.py` |
| FR12.2 | U5 `features/audit/AuditView.tsx` |
| FR13.1–FR13.3 | U5 `features/simulation/SimulationView.tsx` |
| FR14.1、FR14.2 | U1 `app/seed/loader.py` |
| FR14.3 | U1 `tests/masterdata/test_seed.py`；U2 `tests/engine/test_planner.py` |
| NFR6 | U5 `components/StatusBadge.tsx` |
| NFR7 | U5 `styles/tokens.css` |

## 没有单元记录的需求

| 需求 | 应属单元 | 代码位置（人工核对） | 验收证据 |
|-|-|-|-|
| FR1.4 经理只看待审批和自己审批过的单 | U3 | `app/purchase/service.py` | AC-14 |
| FR5.3 固定最初建议合计 | U3 | `app/purchase/service.py` | AC-20 |
| FR5.4 新草稿替换旧草稿 | U3 | `app/purchase/service.py` | AC-21 |
| FR5.5 数据更新后旧草稿作废 | U3 | `app/purchase/service.py` | AC-17 |
| FR6.3 修改后版本加 1 | U3 | `app/purchase/service.py` | AC-21 |
| FR6.4 判定金额取较高者 | U3 | `app/purchase/service.py` | AC-20 |
| FR7.2 确认前核对 | U3 | `app/purchase/service.py` | AC-21 |
| FR7.4 重复确认只算一次 | U3 | `app/purchase/service.py` | `tests/purchase/test_purchase_api.py` |
| FR10.1 已提交单算进在途 | U3 | `app/purchase/service.py` | AC-15、AC-17 |
| FR10.3 全部录入后状态变为已入 WMS | U3、U4 | `app/purchase/service.py`、`app/simulation/api.py` | AC-18、AC-23 |
| FR11.1 拦截并说明原因 | U3 | `app/purchase/service.py` | AC-03、AC-08、AC-12 |
| FR12.1 审计记录 | U3 | `app/purchase/service.py`、`app/purchase/models.py` | AC-14、AC-24 |
| NFR1 安全 | U1、U3 | `app/identity/`、`app/core/errors.py`、`app/purchase/service.py` | 9 个安全场景 |
| NFR2 正确性 | U2、U3 | `app/engine/`、`app/db/types.py` | AC-01、AC-09、AC-16 |
| NFR3 可追溯 | U3 | `app/purchase/service.py` | AC-24 |
| NFR4 可验证 | U4 | `tests/acceptance/` | 22/22 通过 |
| NFR5 可复用 | U1、U3、U4 | `app/main.py` 的 `/api/v1` 路由 | 验收测试都走接口 |
| NFR8 性能 | - | 第一期不设指标 | N/A |
| NFR9 成本 | - | 第一期不部署 | N/A |

没有发现由一个单元标为 N/A 交给另一个单元、却没有单元实现的情况（工具输出没有 `handed_off`）。
