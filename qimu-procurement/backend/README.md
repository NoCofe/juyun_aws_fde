# 栖木采购 第一期后端

FastAPI + SQLAlchemy 2 + Alembic，本地用 SQLite，直接启动，不用 Docker。接口前缀 `/api/v1`，
启动后在 `http://127.0.0.1:8000/docs` 查看自动生成的 OpenAPI 文档。

## 1. 安装

需要 Python 3.12 和 [uv](https://docs.astral.sh/uv/)。在工作区根目录运行：

```bash
uv sync --project qimu-procurement/backend
```

## 2. 配置

所有配置从环境变量读取（也可以复制 `.env.example` 为 `backend/.env` 后修改，`.env` 不提交）：

| 变量 | 必填 | 默认 | 说明 |
|-|-|-|-|
| `QM_DEMO_PASSWORD` | 是 | 无 | 4 个测试账号（B01、B02、M01、admin）的初始密码，至少 8 位；只用于导入时计算哈希 |
| `QM_DATABASE_URL` | 否 | `backend/.data/qimu.db` 的 SQLite | 部署时换成 MySQL 连接 |
| `QM_SEED_DIR` | 否 | 工作区 `test-data/` | 优先读 `data/`，不存在时读 `data 2/` |
| `QM_SESSION_HOURS` | 否 | 12 | 登录会话有效小时数 |

```bash
export QM_DEMO_PASSWORD='自己设定的密码'
```

## 3. 导入初始数据并启动

以下命令在 `qimu-procurement/backend` 目录下运行：

```bash
uv run python -m app.seed reset          # 重建全部表并导入 test-data（可重复执行，恢复初始数据）
uv run uvicorn app.main:app --reload     # 启动，默认 http://127.0.0.1:8000
```

试一下登录：

```bash
curl -i -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d "{\"user_id\": \"B01\", \"password\": \"$QM_DEMO_PASSWORD\"}"
```

迁移脚本按单元分目录放在 `migrations/versions/<单元>/`。要按迁移建库（例如部署到 MySQL）：
`uv run alembic upgrade head`，再执行 `uv run python -m app.seed reset` 导入数据。

## 4. 测试和检查

在工作区根目录运行：

```bash
uv run --project qimu-procurement/backend pytest qimu-procurement/backend/tests -q
bash qimu-procurement/scripts/verify.sh
```

在 `qimu-procurement/backend` 目录下运行格式化、检查和类型检查（合并前必须全部通过）：

```bash
uv run ruff format .
uv run ruff check .
uv run mypy app
```

测试用的临时数据库放在 `backend/.pytest-tmp/`，每个测试一个独立的 SQLite 文件。

## 5. 给其他后端单元的约定

- 模型继承 `app.db.base.Base`；会话依赖 `app.db.session.get_db`；只抛 `app.core.errors.AppError`。
- 当前用户：`app.identity.deps.current_user`；权限：`app.identity.service.require_role`、`can_access_supplier`。
- 主数据函数在 `app.masterdata.service`，第一个参数都是 `db`；写操作只 flush，由接口处理函数 `db.commit()`。
- 路由在 `app/main.py` 挂接：`app.include_router(<module>.api.router, prefix="/api/v1")`。
- 恢复初始数据会删除并重建 `Base.metadata` 里登记的全部表（包括其他单元的表），登录会话保留。
