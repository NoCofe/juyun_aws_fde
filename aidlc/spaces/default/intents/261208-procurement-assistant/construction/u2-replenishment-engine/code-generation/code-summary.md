# 代码生成小结：U2 u2-replenishment-engine（补货计算）

## 做了什么

实现了契约 C1 的补货与凑单计算引擎：纯计算，只用 Python 标准库，金额和覆盖率全部用 `Decimal`。入口 `app.engine.compute(EngineInput) -> EngineOutput`，同样输入输出完全相同。

- R-01 补货判断（现有 + 在途 ≤ 最低库存，停产不补）、R-02 补货量、R-14 在途合并（WMS 在途 + 本系统在途）。
- R-03 一家供应商一个方案，只给当天有商品要补货的供应商出方案。
- R-04 起订额：生效日期不晚于检查日的最新一条；另给出检查日之后最早的下一条（`next_moa`）。同一生效日期出现两条时报错。
- R-05 到 R-07 凑单：候选为在售、当天不补、补货空间 > 0、近 28 天有销量；按覆盖率升序、销量降序、商品编码升序排序；逐个加「补货空间」与「补足差额所需件数（向上取整）」中较小者，凑够即停。
- R-08 凑不够：`meets_moa` 为 false，给出差额 `gap_cny` 和三个选项 `WAIT_NEXT_DAY`、`NEGOTIATE_WAIVER`、`REPORT_RISK`；`lines` 为候选加满后的行，仅供展示。
- R-09 停产商品只进 `excluded`（`DISCONTINUED`），不进 `not_replenished`。
- 不补货原因按契约第 6 节判断条件：`ON_ORDER_SUFFICIENT`（现有 ≤ 最低且现有 + WMS 在途 > 最低）、`SYSTEM_PO_IN_TRANSIT`（现有 + WMS 在途 ≤ 最低，再加本系统在途后 > 最低，带单号和「已有采购单 QM-xxxx 在途」）。
- R-15 `data_stale`：同步时间早于检查日 06:00（+08:00）。
- `moas_applied` 列出输入中每家供应商（含当天不补货的）的起订额和下一条。
- 每行带类型（`REPLENISH`、`TOP_UP`）和中文理由，例如「凑单：覆盖率最低（1.4000），受最高库存限制只能加 16 件」。
- `needs_approval`：合计大于 50,000 元。
- 输入校验：状态只能是 `ACTIVE` 或 `DISCONTINUED`，单价必须是大于 0 的 `Decimal`，数量非负，最低库存大于 0 且不大于最高库存，同步时间必须带时区；不合法时抛 `ValueError` 或 `TypeError`。

## 文件

| 文件 | 内容 |
|-|-|
| `qimu-procurement/backend/app/engine/__init__.py` | 导出 `compute` 和全部数据类型 |
| `qimu-procurement/backend/app/engine/types.py` | 契约 C1 数据类（frozen）和枚举常量 |
| `qimu-procurement/backend/app/engine/rules.py` | 基础规则函数 |
| `qimu-procurement/backend/app/engine/planner.py` | 方案计算、不补货原因、`compute()` |
| `qimu-procurement/backend/tests/engine/__init__.py` | 测试包 |
| `qimu-procurement/backend/tests/engine/fixtures.py` | 读取 `test-data/` CSV 组装 `EngineInput`，构造单个商品 |
| `qimu-procurement/backend/tests/engine/test_smoke.py` | 冒烟测试 |
| `qimu-procurement/backend/tests/engine/test_rules.py` | 基础规则测试 |
| `qimu-procurement/backend/tests/engine/test_planner.py` | 标准答案对照和方案测试 |

## 测试和结果

命令（工作区根目录）：`uv run --no-project --python 3.12 --with pytest python -m pytest -o pythonpath=qimu-procurement/backend qimu-procurement/backend/tests/engine -q`

结果：17 个测试全部通过。

- `test_rules.py`（7 个）：补货判断（含等于最低库存、在途足够、停产）、补货量、在途合并、覆盖率四舍五入、起订额选取和下一条（北岸布艺 8,000 和 9,000）、过期判断、输入校验。
- `test_planner.py`（9 个）：6 家供应商对照 `expected_po_summary.csv`；14 行对照 `expected_po_lines.csv`（顺序、类型、数量、单价、金额、覆盖率）；北岸布艺理由和下一条起订额；凑单超出金额小于最后加入商品的单价；明光灯饰差 3,570、三个选项、水晶吊灯只在 `excluded`；不粘炒锅 `ON_ORDER_SUFFICIENT`；北岸布艺加本系统在途后 `SYSTEM_PO_IN_TRANSIT` 带单号，其他 5 家结论不变；`moas_applied` 覆盖 6 家；同样输入两次结果相同。
- `test_smoke.py`（1 个）。

格式和检查：`ruff format`、`ruff check`（经 `uv run --no-project --with ruff`）通过。

没有执行的测试：无。80% 行覆盖率由 Build and Test 在完整测试套件上测量，本单元没有单独测量。

## 与计划的出入

- Step 5 的测试在 `planner.py` 写完后运行：`app/engine/__init__.py` 按 Step 1 导出 `compute`，导入 `app.engine.rules` 时会同时加载 `planner.py`，所以先写了 `planner.py` 再运行 Step 5 的测试。Step 2 的冒烟测试只检查 `app.engine` 能被找到，不导入它。
- 样例 `test-data/data 2/sales_28d.csv` 带 UTF-8 BOM，`fixtures.py` 用 `utf-8-sig` 读取，带不带 BOM 都能读。
- WMS 在途按 `wms_po_line.csv` 中状态为 OPEN 的行汇总（按 `data-requirements.md` 3.5 节「以 WMS 采购单行为准」），不读库存文件的 `on_order_qty` 列。
- `ruff check` 没有项目配置（U1 的 `pyproject.toml` 还没合入），按 ruff 默认规则检查；另外加跑了 `E,F,UP,B` 规则，也通过。U1 合入后若配置了导入排序（`I`），可能需要按其配置重新排序导入。
- `traceability.json` 手工按 `sensor-traceability` 的格式编写：本代理没有权限运行 `aidlc engine` 命令。
- 契约中 `SupplierMoaInfo.moa` 的类型为 `MoaApplied | None`：检查日没有生效起订额的供应商在 `moas_applied` 中 `moa` 为 None；这样的供应商当天若有商品需要补货，`compute()` 抛 `ValueError`。
