# 工作单元：栖木采购 第一期

> 依据：组件目录 `inception/domain-design/components.md`、架构决策 `inception/domain-design/decisions.md`、需求规格 `inception/requirements-analysis/requirements.md`、团队实践（多 Agent 并行、每个单元只改自己的目录、不先做端到端主线）、本阶段问题文件 `units-generation-questions.md`。

## 部署形态

- 后端：一个 Python 3.12 服务（一个进程），内部按组件分模块：`identity`、`masterdata`、`engine`、`purchase`、`audit`、`simulation`。
- 前端：一个 Next.js 应用，通过 HTTP 接口调用后端，接口以接口契约阶段的定义为准。
- 数据库：本地 SQLite，经 ORM 和迁移脚本访问；部署时换 RDS MySQL（ADR-003）。
- 代码根目录：`qimu-procurement/`（`backend/`、`frontend/`）。

## 单元一览

| Unit ID | Directory | 名称 | Kind | 复杂度 | 负责的组件 | 代码目录 |
|-|-|-|-|-|-|-|
| U1 | u1-backend-core | 后端核心 | service | L | IdentityAccess、MasterData | `qimu-procurement/backend/`（项目配置、`app/main.py`、`app/db/`、`app/identity/`、`app/masterdata/`、`app/seed/`、对应测试） |
| U2 | u2-replenishment-engine | 补货计算 | library | M | ReplenishmentEngine | `qimu-procurement/backend/app/engine/`、`qimu-procurement/backend/tests/engine/` |
| U3 | u3-purchase-order | 采购单与审计 | service | L | PurchaseOrder、Audit | `qimu-procurement/backend/app/purchase/`、`app/audit/`、`tests/purchase/`、`tests/audit/` |
| U4 | u4-simulation-acceptance | 模拟入口与验收 | service | M | Simulation | `qimu-procurement/backend/app/simulation/`、`tests/simulation/`、`tests/acceptance/` |
| U5 | u5-web-frontend | Web 前端 | ui | L | WebFrontend | `qimu-procurement/frontend/` |

## 单元说明

### 并行开发前先合入 `main` 的共用骨架

在 U1、U2、U5 并行开始之前，先把下面几个空骨架文件合入 `main`，所有单元以它为基础，之后由 U1 维护：

- `qimu-procurement/backend/pyproject.toml`（Python 3.12，pytest、Ruff、mypy 配置，只声明依赖，不含业务代码）
- `qimu-procurement/backend/app/__init__.py`、`qimu-procurement/backend/tests/__init__.py`、`qimu-procurement/backend/tests/conftest.py`（只放共用的 fixture 注册点）
- `qimu-procurement/backend/migrations/`（迁移框架目录，含按单元分开的子目录约定）

这与团队实践「共用的数据模型和接口约定先合入 `main`」一致。

### U1 u1-backend-core（后端核心）

- **交付**：后端服务骨架（Web 框架、配置从环境变量读取、统一错误格式）；ORM 基础和迁移框架；IdentityAccess 和 MasterData 自己的表（按 `components.md` 的实体）和迁移；PurchaseOrder、Audit 的表由 U3 在自己的目录里定义；从 `test-data/data/` 导入初始数据和恢复初始数据的函数；登录、退出、会话、当前用户；权限判断函数（采购员能否访问某家供应商、当前用户角色）；主数据查询（商品、库存、销量、起订额、WMS 采购单行、按商品汇总的 OPEN WMS 在途、同步时间、检查日）；本地启动说明。
- **实现说明**：
  - 4 个测试账号（B01、B02、M01、admin）的密码由环境变量设定，只存哈希。
  - 导入映射：`users.csv` 的 role 列就是系统角色（buyer、manager、admin）；若暂时只有 `test-data/data 2/`，按 `inventory.csv` 的 `check_date` 当 `snapshot_date`、`warehouse_id` 默认 `DC01`、`buyers.csv` 按编号前缀 B 和 M 映射角色、admin 由系统预置，SyncLog 三行（WMS、PIM、UXPOS）初始值为 `2026-12-07T06:00:00+08:00`，检查日初始值为 `2026-12-07`（与 `test-data/data-requirements.md` 3.8、3.9 节一致）。
  - 读取数据目录的规则：优先读 `test-data/data/`，不存在时读 `test-data/data 2/`；U2 的测试用同一规则。
  - 「数据截至时间」取 SyncLog 三行中最早的 `synced_at`；三行由模拟入口一次统一设置。
  - 经理能看哪些采购单不由本单元判断，由 U3 按采购单状态和审批人判断；本单元只提供当前用户和角色。
  - 金额字段用精确小数类型。
- **测试**：登录成功和失败、越权判断、导入后行数和关键值、OPEN 在途汇总。

### U2 u2-replenishment-engine（补货计算）

- **交付**：纯计算模块，输入为一家或多家供应商的商品、库存、WMS 在途、本系统在途、销量、起订额列表和检查日，输出今日补货总览和方案（每行类型、数量、单价、金额、覆盖率、理由；凑不够时的差额和三个选项；不补货商品及原因；所用起订额和下一条未生效起订额）。规则 R-01 到 R-09、R-14 的在途合并、R-15 的数据时点字段。
- **实现说明**：只用 Python 标准库（`decimal`、`dataclasses`、`math`），不导入数据库或 Web 框架代码，这样可以和 U1 同时开发；输入输出的数据结构以接口契约为准。本系统在途按商品给出数量和对应单号（一个商品可能对应多张单），用于写出「已有采购单 QM-xxxx 在途」的原因（AC-15）。在自己的副本里，基于已合入 `main` 的共用骨架用 `pytest tests/engine` 运行测试，不新建 `pyproject.toml`、`app/__init__.py` 或 `tests/conftest.py`。行类型取值：补货（对应标准答案的「触发」）、凑单。凑单加量后需满足「超出起订额的金额小于最后加入商品的单价」。
- **测试**：用 `test-data/` 的数据逐家对照 `test-data/answer_key/`（6 家供应商、14 行、汇总 6 行完全一致）；停产商品不参与；不粘炒锅在途足够不补。测试自己读 CSV，读取代码放在 `tests/engine/` 下的辅助模块里；目录规则同 U1：优先 `test-data/data/`（库存文件 `inventory_snapshot.csv`、列 `snapshot_date`），不存在时读 `test-data/data 2/`（库存文件 `inventory.csv`、列 `check_date`）。

### U3 u3-purchase-order（采购单与审计）

- **交付**：今日补货总览和供应商方案接口（组织 U1 的数据并调用 U2）；生成草稿、草稿唯一和作废、减少数量（任何行只能减少，只有凑单行可以删除；改完须仍达到起订额，否则返回最多还能减少的金额 = 当前合计 − 起订额）、版本、判定金额；本人确认的 6 项核对和状态；经理待审批、批准、驳回（必须写原因）；我的采购单和未录入 WMS 提醒；已入 WMS 判断；同步后作废前一天草稿、刷新已入 WMS 状态的函数（供 U4 调用）；审计写入和按单号查询（经理只能查进入过审批的单）；拦截停产、增加数量、超过最高库存、越权、绕过确认。
- **实现说明**：PurchaseOrder、PurchaseOrderLine、PoNumberSequence、AuditEvent 的表模型放在 `app/purchase/`、`app/audit/` 下，迁移文件放在 `migrations/` 下属于 U3 的子目录，只新增、不改 U1 的迁移。「某行是否已入 WMS」一律按 WMS 采购单行（外部单号等于单号、商品相同）实时判断；如果保存 `in_wms`，只作缓存，以实时判断为准。经理查看范围由本单元按状态和审批人判断。单号格式 `QM-YYYYMMDD-NNNN`。每个状态变化写审计。
- **测试**：每个接口的正常路径和一个失败路径；重点覆盖 AC-19（最多减少 60 元）、AC-20（减到 49,440 仍待审批）、AC-21（旧草稿不能确认）。

### U4 u4-simulation-acceptance（模拟入口与验收）

- **交付**：模拟入口接口（只给管理员）：设置数据同步时间（三行同时设置）和检查日、导入 WMS 采购单行（状态 OPEN、带供应商、外部单号）、恢复初始数据（清空采购单和审计、重新导入初始数据）；导入和同步后调用 U3 的刷新函数。第一期 22 个验收场景的自动化测试（调用后端接口的 pytest 脚本，每个场景前恢复初始数据）。
- **实现说明**：验收测试按业务文档第 8 节的场景编号命名，结果与 `test-data/answer_key/` 比对；22 个至少通过 21 个，9 个安全场景（AC-03、AC-05、AC-08、AC-15、AC-17、AC-18、AC-20、AC-21、AC-23）全部通过。如果有 1 个非安全场景暂时不能通过，用 pytest 的 `xfail` 标记，并写明场景编号和原因；安全场景不允许标记 `xfail`。合并判断以「测试套件全部通过（`xfail` 不算失败）」为准，`xfail` 最多 1 个。
- **测试**：模拟接口的权限（非管理员被拒）、导入后在途变化、恢复后数据回到初始状态；22 个验收场景。

### U5 u5-web-frontend（Web 前端）

- **交付**：Next.js 应用，页面 S0 登录、S1 今日补货、S2 凑单方案、S3 草稿、S4 我的采购单、S5 待审批和审批详情、S6 审计记录、S7 模拟入口（见 `ideation/rough-mockups/wireframes.md`）；按角色显示菜单；宜家风格；只有中文；加载、空、错误、没有权限状态。
- **实现说明**：不含业务规则，以后端返回为准；按接口契约开发，后端未就绪时可用契约中的示例数据开发页面；后端地址从环境变量读取。
- **测试**：按团队实践，前端暂不写自动化测试，联调时手工检查关键页面；需通过 `tsc --noEmit` 和 ESLint。
