# 栖木采购 第一期 模拟数据需求

> 用途：交给另一个窗口或 Agent 生成正式模拟数据。
> 依据：领域设计 `aidlc/spaces/default/intents/261208-procurement-assistant/inception/domain-design/components.md`（MasterData、IdentityAccess 的实体）、需求规格 `.../inception/requirements-analysis/requirements.md`（FR14）、业务文档 `aidlc/spaces/default/knowledge/documents/qimu-procurement-business-requirements.md` 第 6、8、9 节，以及现有样例 `test-data/data 2/` 和标准答案 `test-data/answer_key/`。

## 1. 总要求

1. **必须复现标准答案**：用生成的数据、检查日 2026-12-07、按业务规则 R-01 到 R-18 计算，结果必须和 `test-data/answer_key/expected_po_lines.csv`、`expected_po_summary.csv` 逐行、逐金额完全一致。现有样例已经核对过是一致的，所以 **23 个商品、6 家供应商的数值保持不变**，只按下面的格式整理和补充。
2. **必须跑通第一期 22 个验收场景**（业务文档第 8 节，去掉 AC-04、AC-11、AC-13）。跨天、WMS 录入、数据过期这些场景由系统的模拟入口在测试时制造，不需要额外的数据文件。
3. **可重复**：数据是固定文件，不含随机值、不依赖当前时间。系统每次「恢复初始数据」都从这些文件重新导入。
4. **格式**：UTF-8 编码（不带 BOM）、逗号分隔、第一行是列名、换行用 LF。金额写成不带千分位的数字（例如 `8000`、`1800`），不带货币符号。日期 `YYYY-MM-DD`，时间 `YYYY-MM-DDTHH:MM:SS+08:00`。
5. **存放位置**：生成到 `test-data/data/`（不再用带空格的 `data 2`）。`test-data/answer_key/` 保持不动。

## 2. 文件清单

| 文件 | 对应实体 | 行数 | 说明 |
|-|-|-|-|
| `users.csv` | AppUser | 4 | 3 个试用用户 + 1 个管理员 |
| `suppliers.csv` | Supplier | 6 | 与样例相同 |
| `supplier_moa.csv` | SupplierMoa | 7 | 与样例相同 |
| `products.csv` | Product | 23 | 与样例相同 |
| `inventory_snapshot.csv` | InventorySnapshot | 23 | 由样例 `inventory.csv` 整理 |
| `wms_po_line.csv` | WmsPoLine | 4 | 与样例相同 |
| `sales_28d.csv` | Sales28d | 23 | 与样例相同 |
| `sync_log.csv` | SyncLog | 3 | 新增 |
| `check_date.csv` | CheckDate | 1 | 新增 |

## 3. 各文件字段

### 3.1 `users.csv`

| 列 | 类型 | 必填 | 规则 |
|-|-|-|-|
| user_id | 文本 | 是 | 唯一：`B01`、`B02`、`M01`、`admin` |
| name | 文本 | 是 | 林悦、周航、陈思远、管理员 |
| role | 枚举 | 是 | 只能是 `buyer`、`manager`、`admin`（系统角色，不写职位描述） |
| title | 文本 | 否 | 职位描述，例如「软装与家电采购员」「采购经理」；样例 `buyers.csv` 的 role 列移到这里 |
| active | 布尔 | 是 | `true` |

不要在文件里放密码。测试账号的初始密码由系统在开发时通过环境变量设定。

### 3.2 `suppliers.csv`

列：`supplier_id, supplier_name, category, buyer_id`。内容与 `test-data/data 2/suppliers.csv` 完全相同（S01 到 S06；S05 青禾收纳归 B02，其余归 B01）。`buyer_id` 必须是 `users.csv` 里 role 为 `buyer` 的用户。

### 3.3 `supplier_moa.csv`

列：`supplier_id, moa_cny, effective_from, updated_by`。内容与样例相同：6 条 2026-01-01 生效，另有 S01 一条 9000、2026-12-08 生效。同一供应商同一生效日期不能有两条（R-04）。

### 3.4 `products.csv`

列：`sku, product_name, supplier_id, status, unit_cost_cny`。内容与样例相同。`status` 只能是 `ACTIVE` 或 `DISCONTINUED`；P0405 水晶吊灯必须是 `DISCONTINUED`。

### 3.5 `inventory_snapshot.csv`

列：`snapshot_date, sku, warehouse_id, min_qty, max_qty, on_hand_qty, on_order_qty`。

- 由样例 `inventory.csv` 整理：`check_date` 列改名为 `snapshot_date`（值 2026-12-07），新增 `warehouse_id` 列，值全部为 `DC01`。
- 其余数值不变。
- `on_order_qty` 必须等于 `wms_po_line.csv` 中同一商品、状态 `OPEN` 的数量合计（P0105=10、P0402=4、P0601=20、P0604=5，其余为 0）。系统计算时以 WMS 采购单行为准，这一列只用于核对。
- 必须满足 `min_qty ≤ max_qty`，所有数量为非负整数。

### 3.6 `wms_po_line.csv`

列：`wms_po_id, supplier_id, sku, qty, status, source_ref`。内容与样例相同（PO-W1001 到 PO-W1004，状态 `OPEN`，`source_ref` 为空）。`status` 只能是 `OPEN` 或 `CLOSED`。

### 3.7 `sales_28d.csv`

列：`sku, period, qty_sold_28d`。内容与样例相同（period 为 `2026-11-09~2026-12-06`）。

### 3.8 `sync_log.csv`（新增）

列：`source_system, synced_at`。3 行：`WMS`、`PIM`、`UXPOS`，`synced_at` 都是 `2026-12-07T06:00:00+08:00`。

### 3.9 `check_date.csv`（新增）

列：`id, check_date`。1 行：`1, 2026-12-07`。

## 4. 自检清单（生成后请逐条确认）

- [ ] 9 个文件都在 `test-data/data/`，列名和顺序与本文一致
- [ ] 23 个商品、6 家供应商、7 条起订额、4 条 WMS 行的数值与 `test-data/data 2/` 完全一致
- [ ] `inventory_snapshot.csv` 的 `on_order_qty` 与 OPEN 的 WMS 行合计一致
- [ ] P0405 为 `DISCONTINUED`；S05 归 B02
- [ ] 用这份数据手算 6 家供应商，结果与 `expected_po_summary.csv` 一致：北岸布艺 8,060、暖居电器 20,712、山川家具 50,420、明光灯饰差 3,570（不出单）、青禾收纳 6,015、云栖厨具 4,378
- [ ] 文件里没有密码或其他敏感信息
