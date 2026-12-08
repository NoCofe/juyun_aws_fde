# 构建说明：栖木采购系统一期

所有命令从工作区根目录（`juyun/`）执行。

依据：各单元的 `code-generation-plan.md`、`unit-test-instructions.md` 和 `code-summary.md`（`construction/u1-backend-core/`、`u2-replenishment-engine/`、`u5-web-frontend/` 下的 `code-generation/`），以及 `qimu-procurement/backend/README.md`、`qimu-procurement/frontend/README.md`。

## 前置条件

- Python 3.12、uv 0.10 以上
- Node.js 24、npm 11
- 不需要 Docker，不需要外部数据库（本地用 SQLite）

## 安装依赖

```bash
uv sync --project qimu-procurement/backend
npm --prefix qimu-procurement/frontend ci
```

## 环境变量

| 变量 | 用途 | 默认值 |
|-|-|-|
| `QM_DEMO_PASSWORD` | 4 个测试账号的初始密码，必填，只放环境变量 | 无 |
| `QM_DATABASE_URL` | 数据库地址 | `qimu-procurement/backend/.data/qimu.db`（SQLite） |
| `QM_SEED_DIR` | 模拟数据目录 | `test-data/`（优先 `data/`，没有时读 `data 2/`） |
| `QM_SESSION_HOURS` | 会话有效小时数 | 12 |
| `QM_BACKEND_URL` | 前端转发 `/api/*` 的后端地址 | `http://127.0.0.1:8000` |

示例见 `qimu-procurement/backend/.env.example` 和 `qimu-procurement/frontend/.env.example`。

## 初始化数据并启动

```bash
cd qimu-procurement/backend
uv run alembic upgrade head
uv run python -m app.seed reset
uv run uvicorn app.main:app --reload
```

另开终端：

```bash
npm --prefix qimu-procurement/frontend run dev
```

## 构建和检查

一条命令完成全部检查（后端 Ruff、mypy、pytest；前端 ESLint、TypeScript、Vitest、生产构建）：

```bash
bash qimu-procurement/scripts/verify.sh
```

通过时最后一行是 `== 验证通过（2 部分） ==`，退出码 0。

## 常见问题

- **`tsc: command not found`**：前端依赖没装，先运行 `npm --prefix qimu-procurement/frontend ci`。
- **启动后登录失败**：没设置 `QM_DEMO_PASSWORD`，或没运行 `python -m app.seed reset`。
- **`alembic upgrade head` 报多个 head**：新单元的迁移要接在上一个迁移后面，并把目录加到 `alembic.ini` 的 `version_locations`。
- **Vite 提示 `vitest.config.ts` 用了 ESM 语法**：目前只是警告，不影响运行。
