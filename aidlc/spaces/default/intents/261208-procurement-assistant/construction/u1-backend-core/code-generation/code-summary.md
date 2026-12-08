# 代码生成小结：U1 u1-backend-core（后端核心）

## 做了什么

- **后端骨架**：FastAPI 应用 `app/main.py`，路由挂在 `/api/v1`；配置全部从环境变量（前缀 `QM_`）读取；统一错误格式 `{"error": {"code", "message", "details"}}`；校验错误转 400；带请求体的写请求不是 `application/json` 时返回 400；未知路由 404、未处理异常 500 都用同一格式。
- **ORM 和迁移**：SQLAlchemy 2 声明式基类 `app.db.base.Base`、`app.db.session.get_db`；Alembic 环境，迁移按单元分目录（`migrations/versions/u1/0001_core.py`）。
- **10 张表**：`app_user`、`session`、`supplier`、`product`、`supplier_moa`、`inventory_snapshot`、`wms_po_line`、`sales_28d`、`sync_log`、`check_date`，字段与计划一致。
- **模拟数据导入和恢复**：`app/seed/loader.py` 优先读 `test-data/data/`，没有时读 `test-data/data 2/` 并按计划映射；4 个账号的密码用 `QM_DEMO_PASSWORD` 做 PBKDF2-SHA256（60 万次、独立随机盐）；`reset_initial_data` 删除并重建 `Base.metadata` 里登记的全部表（含以后 U3 的表）后重新导入；命令行 `python -m app.seed reset`。
- **主数据函数（契约 C2）**：`app/masterdata/service.py` 实现计划列出的 14 个函数。
- **账号与权限**：`app/identity/`：密码哈希、会话令牌（数据库只存 SHA-256 哈希）、`authenticate`、`create_session`、`resolve_session`、`end_session`、`require_role`、`can_access_supplier`；`current_user` 依赖（Bearer 优先，其次 Cookie `qm_session`）；`POST /auth/login`（Cookie：HttpOnly、SameSite=Lax、Path=/，返回 token 和带 menus 的 user）、`POST /auth/logout`（204）、`GET /auth/me`。
- **本地启动说明**：`qimu-procurement/backend/README.md`。

## 文件

全部路径相对工作区根目录，完整清单见 `source-manifest.json`。

| 位置 | 内容 |
|-|-|
| `qimu-procurement/backend/pyproject.toml`、`uv.lock` | 依赖、pytest、Ruff、mypy 配置 |
| `qimu-procurement/backend/.env.example`、`README.md`、`alembic.ini` | 环境变量示例、启动说明、迁移配置 |
| `app/main.py`、`app/core/config.py`、`app/core/errors.py` | 应用入口、配置、错误格式和 JSON 请求体检查 |
| `app/db/base.py`、`session.py`、`types.py` | 模型基类、引擎和会话、`Money`/`AwareDateTime` 列类型 |
| `app/identity/models.py`、`security.py`、`service.py`、`deps.py`、`api.py` | 账号、会话、权限、登录接口 |
| `app/masterdata/models.py`、`service.py` | 主数据表和契约 C2 函数 |
| `app/seed/loader.py`、`__main__.py` | 导入、恢复初始数据、命令行 |
| `migrations/env.py`、`script.py.mako`、`versions/u1/0001_core.py` | Alembic 环境和 U1 初始迁移 |
| `tests/conftest.py` 及 `tests/core/`、`tests/identity/`、`tests/masterdata/` | 测试 |
| 工作区根 `.gitignore` | 增加 `.data/`、`.pytest-tmp/`、`.venv/`、`__pycache__/`、`.mypy_cache/`、`.ruff_cache/`、`qimu-procurement/backend/.env` |

## 测试和结果

单元测试命令（工作区根目录）：

```bash
uv run --project qimu-procurement/backend pytest qimu-procurement/backend/tests/core qimu-procurement/backend/tests/identity qimu-procurement/backend/tests/masterdata -q
```

结果：**28 passed**（1 个第三方弃用警告，见下文）。`bash qimu-procurement/scripts/verify.sh` 在本单元的副本里也通过（「验证通过（1 部分）」）。

| 测试文件 | 覆盖 |
|-|-|
| `tests/core/test_db_schema.py` | 迁移建表齐全；金额读回为 `Decimal("0.30")`；时间保留 `+08:00`；金额拒绝浮点数 |
| `tests/core/test_errors.py` | 非 JSON 写请求 400；校验错误 400 且格式统一；未知路由 404；`AppError` 带 details 输出 |
| `tests/masterdata/test_seed.py` | 行数（23 商品、6 供应商、7 起订额、23 库存、4 WMS 行、4 用户、3 同步记录、23 销量、1 检查日）；P0405 停产、S05 归 B02、密码只存哈希；恢复后回到初始状态 |
| `tests/masterdata/test_service.py` | OPEN 在途合计（P0105=10、P0601=20 等）；导入后增加、按外部单号查到、单号 `PO-SIM-0001` 起；CLOSED 不计；同步时间取最早一行；检查日不随同步时间变化；主数据查询 |
| `tests/identity/test_auth_api.py` | 登录成功（Cookie 和 Bearer 都能访问 `/auth/me`）；令牌只存哈希；密码错误 401；未登录 401；退出后会话失效；会话过期 401；恢复初始数据后会话仍有效 |
| `tests/identity/test_permissions.py` | B01 能访问 S01 不能访问 S05；经理和管理员不能访问供应商；`require_role` 403 且不带数据 |

检查：`ruff format`、`ruff check`、`mypy app`（strict）全部通过。另外手工试过 `alembic upgrade head` 和 `python -m app.seed reset`。

## 与计划的不同

1. **pytest 临时目录**：计划写的是在 `pyproject.toml` 里加 `--basetemp=.pytest-tmp`。这个相对路径跟随运行目录，从工作区根目录运行时会落在根目录。改为在 `tests/conftest.py` 的 `pytest_configure` 里设成绝对路径 `qimu-procurement/backend/.pytest-tmp/`，与单元测试说明一致。
2. **C2 函数签名**：契约里的主数据和权限函数没有写会话参数。实现中第一个参数都是 `db: Session`，例如 `get_check_date(db)`、`can_access_supplier(db, user, supplier_id)`；`require_role(user, *roles)` 不变。写操作只 flush，由调用方 `db.commit()`（`reset_initial_data` 自己提交）。
3. **`insert_wms_po_line`**：按契约补充规则（供应商由后端按商品查出），签名是 `insert_wms_po_line(db, *, sku, qty, source_ref, wms_po_id=None, status="OPEN")`，不再接收 `supplier_id`；返回新建的行。商品不存在 404，数量不是正数 400，同单同商品重复 409 `INVALID_STATE`。
4. **`wms_open_on_order`**：没有 OPEN 行的商品也返回，值为 0。
5. **恢复初始数据时保留登录会话**：计划写「删除并重建全部已登记的表」。全部表照样重建，但重建前取出 `session` 表的行、重建后放回（账号编号不变），这样管理员在模拟入口恢复数据后不会被登出。有 `tests/identity/test_auth_api.py::test_session_survives_reset_initial_data` 覆盖。
6. **新增 `app/db/types.py`**：计划没有列出这个文件。SQLite 没有原生小数类型，`Money` 在 SQLite 上按文本保存、读写都是 `Decimal`，在 MySQL 上用 `NUMERIC(12,2)`；`AwareDateTime` 按 ISO 8601 文本保存，读回时时区不变（契约要求输出 `+08:00`）。`get_data_synced_at` 和会话过期判断在 Python 里比较时间，不在 SQL 里比较文本。
7. **其他小增加**：`end_session`（退出用）；`AppUserView.menus`（按 FR1.2 的角色菜单）；`alembic.ini`、`migrations/script.py.mako`；命令行缺少或不合规的 `QM_DEMO_PASSWORD` 时只提示字段名和原因，不输出取值；`.gitignore` 多加了 3 个工具缓存目录和 `backend/.env`。

## 需要后续注意

- **`traceability.json` 是手写的**：从副本里运行 `aidlc engine sensor-traceability ...` 两次都被子代理的权限规则拦住。文件按 `code-generation.md` 第 5 步的格式手写，列出分给 U1 的 10 个 FR（来自 `unit-of-work-story-map.md`），全部 OK；需要由主流程重新运行这条命令确认。
- **swarm check**：从主目录运行 `aidlc engine swarm check u1-backend-core --show-output` 成功，28 passed，`"converged":true`。
- **第三方警告**：本次安装解析到 starlette 1.10，它提示 `httpx` 配合 TestClient 已弃用、建议改装 `httpx2`。计划指定的是 httpx，所以没有改，测试不受影响。
- **与 U2 合并**：`pyproject.toml` 存在后，`verify.sh` 会用 `uv run --project` 跑全部 `tests/`，U2 的 `tests/engine/` 也会在这个环境里运行（只用标准库，应该没有问题）。`tests/` 下有 `__init__.py`，U2 的测试辅助模块如果按包导入，需要 `tests/engine/__init__.py`。
- **会话 Cookie 没有设置 `Secure`**：第一期只在本地 http 运行。部署到 AWS 用 https 时应加上。
