# 代码生成计划：U1 u1-backend-core（后端核心）

## Summary

- Builds: FastAPI 后端骨架、SQLAlchemy 2 和 Alembic、账号与权限（登录、会话、权限函数）、主数据表和查询、模拟数据导入与恢复
- Touches: `qimu-procurement/backend/`（`pyproject.toml`、`app/main.py`、`app/core/`、`app/db/`、`app/identity/`、`app/masterdata/`、`app/seed/`、`migrations/`、`tests/core/`、`tests/identity/`、`tests/masterdata/`）
- Tests: 约 12 个 pytest 测试（登录、会话、权限、错误格式、导入、主数据查询）
- Adds: 3 个上游未要求的数据元素：Session.token_hash、AppUser.created_at、SyncLog 的 updated_by；see Assumptions

## 依据

- 接口契约：`inception/contract-design/contract-summary.md` 第 2 节、第 4 节 C2（含技术基础）、第 6 节 `/auth/*` 和补充规则（Cookie、JSON 请求体）
- 组件和实体：`inception/domain-design/components.md` IdentityAccess、MasterData；ADR-003、ADR-004、ADR-005
- 单元说明：`inception/units-generation/unit-of-work.md` U1、共用骨架；数据需求 `test-data/data-requirements.md`
- 需求：`inception/requirements-analysis/requirements.md` FR1.1、FR1.3、FR1.5、FR1.6、FR10.2、FR10.4、FR11.2、FR14.1–FR14.3、NFR1、NFR2、NFR5

## 共用骨架

U1 负责 `pyproject.toml`、`app/__init__.py`、`tests/__init__.py`、`tests/conftest.py` 和 `migrations/` 框架。U2 不依赖这些文件（用 `uv run --no-project` 运行自己的测试），U3、U4 在 U1 合入后以它为基础。

## 步骤

- [ ] Step 1：项目结构和配置：`qimu-procurement/backend/pyproject.toml`（Python 3.12；依赖 fastapi、uvicorn、sqlalchemy 2、alembic、pydantic 2、pydantic-settings、httpx；开发依赖 pytest、ruff、mypy；pytest 的 `pythonpath=["."]`、`--basetemp=.pytest-tmp`，ruff 和 mypy 配置），运行 `uv sync --project qimu-procurement/backend` 安装；`app/__init__.py`；`app/core/config.py`（从环境变量读取：`QM_DATABASE_URL`，默认 `qimu-procurement/backend/.data/qimu.db` 的 SQLite；`QM_SEED_DIR`，默认工作区 `test-data/`；`QM_DEMO_PASSWORD`，测试账号初始密码，必填；`QM_SESSION_HOURS`，默认 12）；`.env.example`；`.gitignore` 增加 `.data/`、`.pytest-tmp/`、`.venv/`。（NFR1）
- [ ] Step 2：测试运行器：`tests/__init__.py`、`tests/conftest.py`（每个测试用独立的 SQLite 文件、设置 `QM_DEMO_PASSWORD`、提供 FastAPI `TestClient`），运行 `unit-test-instructions.md` 中的命令。
- [ ] Step 3：公共基础：`app/core/errors.py` 的 `AppError`（http_status、code、message、details）和全局错误处理，输出 `{"error": {...}}`；FastAPI 校验错误转 400；写请求非 `application/json` 返回 400（契约补充规则）；`app/main.py` 创建应用、挂接路由 `app.include_router(<module>.api.router, prefix="/api/v1")`。（C2、NFR5）
- [ ] Step 4：数据模型和迁移：`app/db/base.py`（`Base`）、`app/db/session.py`（引擎、`get_db` 依赖）；`migrations/` 的 Alembic 环境，`version_locations` 按单元分子目录（`migrations/versions/u1/`，U3 以后新增 `migrations/versions/u3/`）；U1 的表和字段：
  - `app_user`：user_id（主键）、name、role（buyer、manager、admin）、title、password_hash、active、created_at（FR1.1、FR1.2）
  - `session`：session_id（主键）、token_hash、user_id、created_at、expires_at（FR1.1、FR1.6）
  - `supplier`：supplier_id（主键）、supplier_name、category、buyer_id（FR1.3）
  - `product`：sku（主键）、product_name、supplier_id、status、unit_cost_cny（Numeric 12,2）（FR2.9、NFR2）
  - `supplier_moa`：supplier_id + effective_from（联合主键）、moa_cny（Numeric 12,2）、updated_by（FR2.4）
  - `inventory_snapshot`：snapshot_date + sku（联合主键）、warehouse_id、min_qty、max_qty、on_hand_qty、on_order_qty（FR2.1、FR2.2）
  - `wms_po_line`：wms_po_id + sku（联合主键）、supplier_id、qty、status（OPEN、CLOSED）、source_ref（索引）（FR10.2、ADR-004）
  - `sales_28d`：sku（主键）、period、qty_sold_28d（FR2.6）
  - `sync_log`：source_system（主键）、synced_at、updated_by（FR3.2、FR13.1）
  - `check_date`：id（主键）、check_date（FR10.4、ADR-005）
  - 初始迁移 `migrations/versions/u1/0001_core.py`。
- [ ] Step 5：为 Step 4 写并运行测试：建表后表齐全；金额字段读回仍为 `Decimal`。
- [ ] Step 6：数据导入和恢复：`app/seed/loader.py`：按 `test-data/data-requirements.md` 读取 `test-data/data/`；不存在时读 `test-data/data 2/` 并做映射（`check_date` 列当 `snapshot_date`，`warehouse_id` 默认 `DC01`，`buyers.csv` 按编号前缀 B、M 映射 buyer、manager，`title` 取原 role 列，预置 admin，SyncLog 三行初始 `2026-12-07T06:00:00+08:00`，检查日初始 `2026-12-07`）；4 个账号密码用 `QM_DEMO_PASSWORD` 做 PBKDF2-SHA256 哈希；`reset_initial_data()` 删除并重建全部已登记的表（包括以后 U3 的表）再导入；命令行入口 `python -m app.seed reset`。（FR14.1–FR14.3、FR13.3）
- [ ] Step 7：为 Step 6 写并运行测试：导入后行数（23 商品、6 供应商、7 起订额、23 库存、4 WMS 行、4 用户、3 同步记录）、关键值（P0405 停产、S05 归 B02）；恢复后数据回到初始状态。
- [ ] Step 8：主数据查询：`app/masterdata/service.py` 实现契约 C2 的全部函数：`get_check_date`、`get_data_synced_at`（三行最早）、`list_suppliers_for_buyer`、`get_supplier`、`list_products`、`list_moas`、`get_inventory`、`wms_open_on_order`（按商品合计 OPEN 行）、`wms_lines_by_source_ref`、`get_sales_28d`、`set_sync_time`（三行同时设置）、`set_check_date`、`insert_wms_po_line`（status 默认 OPEN；supplier_id 按商品查出；wms_po_id 缺省生成 `PO-SIM-NNNN`）、`reset_initial_data`。（C2、FR10.2、FR10.4、FR13.1、FR13.2）
- [ ] Step 9：为 Step 8 写并运行测试：OPEN 在途合计（P0105=10、P0601=20）；导入一行后合计增加；同步时间取最早一行；检查日不随同步时间变化。
- [ ] Step 10：账号与权限：`app/identity/`：`security.py`（PBKDF2 哈希和校验、会话令牌生成，只保存令牌哈希）；`service.py`（`authenticate`、`create_session`、`resolve_session`、`can_access_supplier`、`require_role`）；`deps.py`（`current_user` 依赖：读取 Cookie `qm_session` 或 `Authorization: Bearer`，过期或无效抛 401）；`api.py` 的 `router`：`POST /auth/login`（设置 Cookie：HttpOnly、SameSite=Lax、Path=/；返回 token 和 user，含按角色的 menus）、`POST /auth/logout`、`GET /auth/me`。（FR1.1、FR1.3、FR1.5、FR1.6、FR11.2、NFR1、C4）
- [ ] Step 11：为 Step 10 写并运行测试：登录成功（Cookie 和 Bearer 都能访问 `/auth/me`）、密码错误 401、未登录 401、退出后会话失效、B01 能访问 S01 不能访问 S05、非 JSON 写请求 400、错误响应格式。
- [ ] Step 12：本地启动说明和检查：`qimu-procurement/backend/README.md`（安装、设置 `QM_DEMO_PASSWORD`、`python -m app.seed reset`、`uvicorn app.main:app --reload`）；运行 `ruff format`、`ruff check`、`mypy app`。
- [ ] Step 13：写 `code-summary.md`、`source-manifest.json`、`traceability.json`。

## Assumptions

- `Session.token_hash`（Step 4、Step 10）：会话令牌只存哈希，数据库泄露时令牌不能直接使用（NFR1）。
- `AppUser.created_at`（Step 4）：记录测试账号的导入时间，便于排查恢复数据的问题。
- `SyncLog.updated_by`（Step 4、Step 8）：记录是哪位管理员修改了模拟同步时间，审计时可追溯（FR12.1 的系统触发记录填管理员）。

## 测试说明

测试数量和运行方式见 `unit-test-instructions.md`。80% 行覆盖率下限（mvp 方案）由 Build and Test 在完整测试套件上测量。持续集成阶段已跳过，合并前在本地运行检查。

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
