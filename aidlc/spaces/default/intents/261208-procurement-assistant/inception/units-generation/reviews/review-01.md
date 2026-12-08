## Review

**Verdict:** READY
**Reviewer:** aidlc-architecture-reviewer-agent
**Date:** 2026-12-08T08:21:41Z
**Iteration:** 1
**Verdict Dictated:** no

### Findings

| ID | Severity | Location | Finding | Required action | Status |
|---|---|---|---|---|---|
| R-01 | Major | aidlc/spaces/default/intents/261208-procurement-assistant/inception/units-generation/unit-of-work-dependency.md > 目录归属（避免并行冲突） | `qimu-procurement/` 目前还不存在（全新项目）。U2 和 U1 同时开发、且各自的副本里没有对方的代码，但 `pyproject.toml`（pytest、Ruff、mypy 配置）、`backend/app/__init__.py`、`backend/tests/` 根下的 `conftest.py` 都归 U1。U2 要在 `app/engine/` 下跑 pytest、Ruff 和 mypy（团队实践要求合并前全部通过），就必须自己创建这些文件，而这些文件在 U1 的目录里，合并时两边会冲突；不创建则 U2 的测试在自己的副本里跑不起来，违反「每个单元只用自己的代码和现有项目内容就能通过自己的测试」。 | 在 U2 的目录归属或实现说明里写清楚：U2 在自己的副本里如何运行测试（例如 U2 只建 `app/engine/__init__.py` 和 `tests/engine/`，用 `pytest tests/engine` 加命令行参数运行，不建 `pyproject.toml` 和 `app/__init__.py`），或者把这几个骨架文件改成在并行开发前先合入 `main` 的共用内容（与团队实践「共用的数据模型和接口约定先合入 main」一致）。 | New |
| R-02 | Major | aidlc/spaces/default/intents/261208-procurement-assistant/inception/units-generation/unit-of-work.md > U1 交付「全部实体的表（… PurchaseOrder、Audit 的表结构）」 | PurchaseOrder、PurchaseOrderLine、PoNumberSequence、AuditEvent 在 `components.md` 里归 PurchaseOrder 和 Audit 组件（即 U3），但表结构和迁移脚本放在 U1 的 `app/db/` 里，U3 的目录只有 `app/purchase/`、`app/audit/`。U3 的功能设计一旦需要调整自己的表（例如加索引、加字段、调整 `in_wms` 缓存列、单号序列的并发写法），就只能改 U1 的目录或在自己目录里另写迁移，两种做法都会和「每个单元只改自己的目录」冲突，迁移脚本还可能出现两条分支。 | 二选一并写进 `unit-of-work.md` 和目录归属表：(a) U3 自己的表模型和迁移放在 `app/purchase/`、`app/audit/` 下，U1 只建自己组件的表并提供迁移框架；或 (b) 保留 U1 建全部表，同时写明 U3 需要改表时的做法（例如只允许在 U1 合入后由 U3 新增迁移文件到指定目录，且不改 U1 已有迁移）。 | New |
| R-03 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/units-generation/unit-of-work.md > U4 实现说明（22 个至少通过 21 个） | 团队实践规定「合并前在本地跑格式化、检查和测试，全部通过才合并」，而验收标准允许 22 个场景中有 1 个不通过（非安全场景）。如果 U4 的验收测试里有一个场景失败，按合并规则 U4 不能合入，按验收标准却算完成，两条规则对 U4 没有统一说法。 | 在 U4 实现说明里写明允许失败的场景如何体现（例如用 `xfail` 并写明原因和场景编号，安全场景不允许标记），以及合并判断以哪条为准。 | New |
| R-04 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/units-generation/unit-of-work.md > U1 实现说明（若暂时只有 `test-data/data 2/`） | `test-data/data/` 目前不存在，只有 `test-data/data 2/`；后者没有 `sync_log.csv` 和 `check_date.csv`，`buyers.csv` 也只有 3 行。U1 的回退映射写了角色和快照日期，但没写 SyncLog 三行和检查日的初始值。「数据截至」显示（FR3.2、AC-01、AC-25）和恢复初始数据依赖这两个值。 | 在回退映射里补上：SyncLog 三行（WMS、PIM、UXPOS）初始值 `2026-12-07T06:00:00+08:00`，检查日初始值 `2026-12-07`，与 `test-data/data-requirements.md` 3.8、3.9 节一致。 | New |
| R-05 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/units-generation/unit-of-work.md > U2 交付（输入列表） | FR3.3 和 AC-15 要求不补货原因显示「已有采购单 QM-xxxx 在途」，这个原因由 U2 输出（story map FR3.3 行），但 U2 的输入只写了「本系统在途」，没有说明需要带上单号。U2 和 U3 并行或先后开发时，若输入只有数量，U2 写不出这条原因，AC-15 会失败。 | 在 U2 输入说明（或交给接口契约阶段的要点）中写明本系统在途按商品给出数量和对应单号。 | New |
| R-06 | Minor | aidlc/spaces/default/intents/261208-procurement-assistant/inception/units-generation/unit-of-work.md > U2 测试（用 `test-data/` 的数据逐家对照） | U2 不导入 U1 的数据导入代码，测试要自己读 CSV；但没说读 `test-data/data/` 还是 `test-data/data 2/`，两者列名不同（`inventory.csv` 的 `check_date` 与 `inventory_snapshot.csv` 的 `snapshot_date`）。不同 Agent 可能各写一套读法，数据换目录后 U2 测试失效。 | 写明 U2 测试读取的目录和列名（建议与 U1 回退规则一致：优先 `data/`，没有时读 `data 2/`），并把 CSV 读取放在 `tests/engine/` 下自己的辅助代码里。 | New |

### Validation Tool Results

| Tool | Result | Interpretation |
|---|---|---|
| 边块手工检查（`unit-of-work-dependency.md` 的 yaml） | PASS：5 个单元名唯一；`depends_on` 只引用已声明单元；无自依赖；无环（U3 依赖 U1、U2，U4 依赖 U1、U3）；kind 取值均在 `service \| spec \| ui \| packaging \| library` 内 | 结构可供并行批次计算 |
| traceability.json 对照 story map（本地脚本） | PASS：56 个 FR 子编号与需求规格一致，story map 也是 56 行，每个 `OK` 目标单元都出现在该行的 Units 单元格中 | 需求覆盖完整；NFR 未单独列行（本阶段可选） |
| 组件到单元映射核对 | PASS：7 个组件全部有归属，组件依赖（含 IdentityAccess 依赖 MasterData、Audit 依赖 IdentityAccess）在单元层面没有反向边 | 与 ADR-001、ADR-002、ADR-006 一致 |

### Summary

拆分和依赖图结构正确，需求和页面 S0 到 S7 都有归属，无环。主要风险在并行开发的落地：全新项目下 U2 缺少归 U1 的项目配置和包骨架，U3 自己的表却建在 U1 的目录里；批准前建议把这两处目录归属写清楚，避免并行单元合并时冲突或测试跑不起来。
