# 代码生成计划：U2 u2-replenishment-engine（补货计算）

## Summary

- Builds: 纯计算的补货与凑单引擎（R-01 到 R-09、R-14 在途合并、R-15 数据时点），对照标准答案测试
- Touches: `qimu-procurement/backend/app/engine/`、`qimu-procurement/backend/tests/engine/`
- Tests: 约 12 个 pytest 单元测试（每条规则 1 个，外加 6 家供应商对照 `test-data/answer_key/`）

## 依据

- 接口契约 C1：`inception/contract-design/contract-summary.md` 第 3 节和第 6 节补充规则（`moas_applied`、不补货原因判断条件、停产只进 `excluded`）
- 单元说明：`inception/units-generation/unit-of-work.md` U2
- 需求：`inception/requirements-analysis/requirements.md` FR2.1–FR2.11、FR3.3、FR3.4、FR4.1、FR4.2、FR10.4、FR14.3
- 规则原文：业务文档第 6 节 R-01 到 R-09、R-14、R-15

## 独立开发说明

U2 与 U1、U5 同时开发，副本里没有 U1 的 `pyproject.toml`、`app/__init__.py`。本单元只创建 `app/engine/`（含 `__init__.py`）和 `tests/engine/`，`app` 作为命名空间包导入；测试用 `uv run --no-project --with pytest` 运行，不依赖 U1 的骨架。只用 Python 标准库。U1 合入后同一命令仍可运行。

## 步骤

- [ ] Step 1：创建 `qimu-procurement/backend/app/engine/__init__.py`（导出 `compute` 和数据类型）。（C1）
- [ ] Step 2：确认测试命令可运行：创建 `qimu-procurement/backend/tests/engine/__init__.py` 和一个最小冒烟测试，运行 `unit-test-instructions.md` 中的命令。
- [ ] Step 3：实现 `app/engine/types.py`：数据类 `EngineInput`、`SupplierInput`、`MoaInput`、`ProductInput`、`SystemOnOrder`、`EngineOutput`、`SupplierPlan`、`MoaApplied`、`PlanLine`、`ExcludedProduct`、`NotReplenished`、`SupplierMoaInfo`（`moas_applied` 的元素：supplier_id、supplier_name、moa、next_moa），字段与契约 C1 和第 6 节补充规则一致；金额和覆盖率用 `Decimal`。（C1、FR2.11、NFR2）
- [ ] Step 4：实现 `app/engine/rules.py` 的基础函数：在途合计（WMS 在途 + 本系统在途，R-14）、是否需要补货（R-01，停产不补，R-09）、补货量（R-02）、补货空间、覆盖率（四舍五入 4 位，ROUND_HALF_UP，R-06）、起订额选取（生效日期不晚于检查日的最新一条，以及检查日之后的下一条，R-04）、数据是否过期（同步时间早于检查日 06:00 +08:00，R-15）。（FR2.1、FR2.2、FR2.4、FR2.9、FR2.10、FR3.4、FR10.4）
- [ ] Step 5：为 Step 4 写并运行测试：补货判断（含等于最低库存时补，P0202）、补货量、在途合并、覆盖率取整、起订额选取（北岸布艺检查日 2026-12-07 取 8,000、下一条 9,000）、过期判断。
- [ ] Step 6：实现 `app/engine/planner.py`：每家供应商出方案（R-03）；合计不够起订额时选凑单候选（在售、当天不补、补货空间 > 0、近 28 天有销量，R-05），按覆盖率升序、销量降序、商品编码升序排序（R-06），逐个加「补货空间」与「补足差额所需件数（向上取整）」中较小者，凑够即停（R-07）；候选加满仍不够时给出差额和三个选项、不出方案（R-08）；停产商品放 `excluded`；每行类型（`REPLENISH`、`TOP_UP`）和中文理由（例如「受最高库存限制只能加 16 件」）；不补货原因按契约判断条件输出 `ON_ORDER_SUFFICIENT`、`SYSTEM_PO_IN_TRANSIT`（带单号和中文原因「已有采购单 QM-xxxx 在途」）；`moas_applied` 覆盖输入中的每家供应商；入口 `compute()`。（FR2.3、FR2.5–FR2.8、FR3.3、FR4.1、FR4.2）
- [ ] Step 7：为 Step 6 写并运行测试：测试辅助模块 `tests/engine/fixtures.py` 读取 CSV（优先 `test-data/data/`，不存在时读 `test-data/data 2/`；库存文件和日期列名按两种格式处理；同步时间默认 `2026-12-07T06:00:00+08:00`），组装 `EngineInput`；逐家对照 `test-data/answer_key/expected_po_lines.csv`（14 行：商品、类型「触发」对应 `REPLENISH`、数量、单价、金额、覆盖率）和 `expected_po_summary.csv`（6 行：触发合计、合计、差额、是否达标）；明光灯饰差 3,570 且不出方案、水晶吊灯在 `excluded`；不粘炒锅为 `ON_ORDER_SUFFICIENT`；给北岸布艺加本系统在途后为 `SYSTEM_PO_IN_TRANSIT` 并带单号；凑单后超出起订额的金额小于最后加入商品的单价；同样输入两次结果相同。
- [ ] Step 8：运行 `ruff format`、`ruff check`（经 `uv run --no-project --with ruff`）检查本单元目录。
- [ ] Step 9：写 `code-summary.md`、`source-manifest.json`、`traceability.json`。

## 测试说明

测试数量和运行方式见 `unit-test-instructions.md`。80% 行覆盖率下限（mvp 方案）由 Build and Test 在完整测试套件上测量；本单元不设单独阈值。持续集成阶段已跳过，合并前在本地运行检查。

## Testing Contract

```json
{
  "version": 1,
  "methodology": "test-after",
  "source": "team",
  "ordering": "每写完一层代码，就写并运行这一层的简单测试；用来对照 `test-data/answer_key/` 标准答案的验收场景测试照常保留并执行。",
  "scope": "mvp",
  "test_strategy": "minimal",
  "project_type": "greenfield",
  "applicable_notes": [
    {
      "layer": "org",
      "text": "We treat tests as a first-class deliverable in every Bolt. The specific\nmethodology (TDD, BDD, ATDD, or classic test-after) is affirmed at\npractices-discovery and recorded in `team.md` under this heading with explicit\n`Methodology` and `Ordering` fields; Code Generation resolves those fields\nindependently from coverage, tooling, and scope notes.\n\nWhen no posture has been affirmed, our default per scope is:\n- **Methodology**: test-after\n- **Ordering**: implement each applicable testable layer, then write and run\n  that layer's tests.\n- `mvp`, `enterprise`, `feature`, `infra` add an 80% line-coverage\n  floor and CI execution before merge.\n- `bugfix`, `security-patch` add a targeted regression for the specific\n  bug/vulnerability and require the existing suite to remain green.\n- `express` uses the Minimal strategy: requirement-driven unit tests (one per\n  requirement, with a happy-path floor per component); existing tests remain\n  green.\n- `poc`, `refactor`, `workshop`, `classic` add no extra new-test floor and require the\n  existing suite to remain green.\n\nThe active `Test Strategy` still applies in every scope and determines test\nvolume/types. Scope floors are additive; they never reduce or replace the\nselected strategy.\n\nBuild and Test verifies defined coverage floors and affirmed quality targets;\nthey may not be weakened to make a step pass.\n\nAffirm a stricter posture in `team.md` if the team commits to one."
    },
    {
      "layer": "team",
      "text": "我们把测试当作每个单元的交付物，边开发边写测试，测试先保持简单。验收以业务文档的验收场景和固定的标准答案为准。\n\n- **Methodology**: test-after\n- **Ordering**: 每写完一层代码，就写并运行这一层的简单测试；用来对照 `test-data/answer_key/` 标准答案的验收场景测试照常保留并执行。\n- **Methodology evidence**: 用户在 Q3 中说：「今天做的 Web 系统，边做边写测试用例，测试先简单一点（按 test-after：每写完一层就写这一层的简单测试；验收场景测试照常保留，用来对照标准答案）。」\n- 第一期不设覆盖率下限。\n- 第一期验收场景必须通过：22 个场景至少通过 21 个，9 个安全场景（AC-03、AC-05、AC-08、AC-15、AC-17、AC-18、AC-20、AC-21、AC-23）必须全部通过。\n- 计算结果与 `test-data/answer_key/` 中的标准答案逐行、逐金额完全一致才算通过，不做近似比较；每次跑验收前先把模拟数据恢复到同一份初始数据。\n- 合并前在本地跑格式化、检查和测试，全部通过才合并。\n- 工具：后端用 pytest；验收场景用直接调用后端接口的 pytest 脚本；前端暂不写自动化测试，联调时手工检查关键页面。"
    }
  ],
  "obligations": {
    "strategy": "minimal",
    "strategy_volume": [
      "One verifiable test per requirement at the narrowest effective level.",
      "At least one happy-path unit test per component.",
      "Unit tests are the default; a bugfix/security scope floor may require an integration or E2E regression when that is the narrowest level that reproduces the defect."
    ],
    "scope_floor": [
      "Meet an 80% line-coverage floor.",
      "Run the selected tests in CI before merge."
    ],
    "combination_rule": "Apply every selected-strategy obligation and every scope-floor obligation; neither replaces the other, and a targeted scope regression may add the narrowest necessary test type beyond the strategy default."
  },
  "plan_profile": {
    "methodology": "test-after",
    "runner_step": "Bootstrap the minimal test runner/configuration and record the exact unit-scoped command.",
    "runner_ready_before_first_test": true,
    "testable_layers": [
      "Data model / database behavior",
      "Repository / data access",
      "Business logic",
      "API / endpoint",
      "Frontend behavior"
    ],
    "steps": [
      "Project structure and production configuration skeleton.",
      "Bootstrap the minimal test runner/configuration and record the exact unit-scoped command.",
      "Data model / database behavior - implement.",
      "Data model / database behavior - write and run its tests after implementation.",
      "Repository / data access - implement.",
      "Repository / data access - write and run its tests after implementation.",
      "Business logic - implement.",
      "Business logic - write and run its tests after implementation.",
      "API / endpoint - implement.",
      "API / endpoint - write and run its tests after implementation.",
      "Frontend behavior - implement.",
      "Frontend behavior - write and run its tests after implementation.",
      "Environment/build configuration.",
      "Documentation and traceability."
    ]
  },
  "input_sha256": "sha256:90f7705129fb1d885094d1a005682db6de7e8200249dcbdb52d6cdbd3fef80fd",
  "contract_sha256": "sha256:a36bd82fb047ad969c46a1b773220901b882442f94da0473e12c4204edadb424"
}
```
