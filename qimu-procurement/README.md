# 栖木采购 · 一期 Web

一期覆盖采购员补货与采购单、经理审批、经理和管理员审计、管理员模拟入口。
模拟入口只操作本系统的演示库，不连接真实 WMS。对话助手及其验收属于二期。

## 本地启动

需要 Python 3.12、uv 和满足前端锁文件要求的 Node.js（推荐 24 LTS）。

在仓库根目录安装依赖：

```sh
uv sync --project qimu-procurement/backend --locked
npm --prefix qimu-procurement/frontend ci
```

第一个终端启动后端（使用专门的演示 SQLite 库；初始化命令会重建该库）：

```sh
cd qimu-procurement/backend
export QM_DATABASE_URL='sqlite:///./.data/qimu-demo.db'
export QM_DEMO_PASSWORD='<请替换为至少 8 位的本地演示密码>'
uv run python -m app.seed reset
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

另一个终端从仓库根目录运行 `npm --prefix qimu-procurement/frontend run dev`，
打开 [http://localhost:3000](http://localhost:3000)。演示账号为采购员 `B01`、`B02`，
经理 `M01` 和管理员 `admin`，密码使用上面设置的本地演示密码。不要在生产环境使用演示入口或账号。

初始化优先读取 `test-data/data/`，没有该目录时读取 `test-data/data 2/`。
详见[后端配置](backend/README.md)和[前端配置](frontend/README.md)。

## 验证

从仓库根目录运行 `bash qimu-procurement/scripts/verify.sh`。
该脚本运行前后端的代码检查、类型检查和测试（含一期 API 验收），并构建前端生产包。
前端和后端分别执行 **80% 行覆盖率门槛**，避免高覆盖率的一侧掩盖另一侧的缺口。
前端统计 `src/` 中的 TypeScript 源码（包括未被测试导入的页面、组件和模拟模式），
排除测试和类型声明文件；后端统计 `app/`。

只跑覆盖率检查：

```sh
npm --prefix qimu-procurement/frontend run test:coverage
(cd qimu-procurement/backend && uv run --locked pytest tests -q \
  --cov=app --cov-report=term-missing --cov-report=json:coverage.json --cov-fail-under=80)
```

前端 HTML 报告在 `frontend/coverage/index.html`，机器可读摘要在
`frontend/coverage/coverage-summary.json`；后端机器可读摘要在 `backend/coverage.json`。
覆盖率报告不提交到 Git。
验收使用隔离的 SQLite 数据库和仓库中的样例/标准答案，不访问真实采购系统。

只运行一期 API 验收：

```sh
uv run --project qimu-procurement/backend pytest qimu-procurement/backend/tests/acceptance -q
```
