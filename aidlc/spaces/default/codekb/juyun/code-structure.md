# Code Structure

组件职责与依赖见 `component-inventory.md`；版本见 `technology-stack.md`。本文件只记录目录组织、文件分类和代码约定。

## 目录组织

```text
juyun/
├── qimu-procurement/
│   ├── README.md, PHASE2.md          一期与二期使用说明、验证结果
│   ├── backend/                      FastAPI 后端（uv 项目）
│   │   ├── app/
│   │   │   ├── main.py               应用入口，挂接全部 router 与 /mcp
│   │   │   ├── core/                 config.py（QM_ 环境变量）, errors.py（统一错误、JSON 写请求中间件）
│   │   │   ├── db/                   base.py, session.py（get_db, get_session）, types.py（Money, AwareDateTime）
│   │   │   ├── identity/             models, security（PBKDF2、会话令牌哈希）, service, deps, api
│   │   │   ├── masterdata/           models（供应商、商品、MOA、库存快照、WMS 行、销量、同步、检查日）, service
│   │   │   ├── engine/               types, rules（纯函数规则）, planner（compute）
│   │   │   ├── purchase/             models（采购单、行、编号序列、审计）, schemas, service, api
│   │   │   ├── simulation/           api（管理员模拟入口）
│   │   │   ├── seed/                 loader, __main__（python -m app.seed reset）
│   │   │   ├── assistant/            二期：api, service, intents, policy, schemas, cloud
│   │   │   ├── knowledge/            二期：retrieval, schemas, catalog.json, scenarios.json
│   │   │   └── mcp_gateway/          二期：auth（令牌签发与校验）, server（FastMCP 只读工具）
│   │   ├── migrations/versions/{u1,u3,phase2}/   Alembic 迁移，按单元分目录
│   │   └── tests/                    按模块镜像分目录 + acceptance/ + knowledge_acceptance/
│   ├── agentcore/                    Nova 意图分类 Runtime（独立 uv 项目）
│   │   ├── runtime.py, Dockerfile, runtime-stack.yaml, tests/test_runtime.py
│   ├── frontend/                     Next.js 16（npm）
│   │   └── src/
│   │       ├── app/                  App Router 页面（每个页面是薄壳，套 AppShell）
│   │       ├── features/             按功能分目录：approvals, assistant, audit, auth, orders, replenishment, simulation
│   │       ├── components/           通用 UI（Button, Dialog, Table, TopNav, AppShell…）
│   │       ├── lib/                  api.ts（fetch 封装）, endpoints.ts, types.ts, session.tsx, labels.ts…
│   │       ├── mocks/                NEXT_PUBLIC_QM_USE_MOCKS=1 时的假后端
│   │       └── styles/               tokens 与分区 CSS
│   ├── knowledge/                    知识维护说明与 quality-checks.json
│   ├── skills/procurement-assistant/ SKILL.md 与 references/mcp-clients.md
│   └── scripts/verify.sh             本地全量验证脚本
└── test-data/
    ├── data 2/                       一期种子 CSV（7 个文件）
    ├── answer_key/                   标准答案 CSV
    ├── data-requirements.md          正式种子数据需求
    └── knowledge/                    合成算例 scenario_evaluation.json 与 validate_scenarios.py
```

## 文件分类（后端 `app/`）

| 类别 | 文件 |
|---|---|
| Model/Entity | `identity/models.py`, `masterdata/models.py`, `purchase/models.py`, `engine/types.py`, `knowledge/schemas.py`, `assistant/schemas.py`, `purchase/schemas.py` |
| Controller/Handler | `*/api.py`, `mcp_gateway/server.py`（工具与 `McpEndpoint`）, `mcp_gateway/auth.py`（`/mcp-token`） |
| Service/UseCase | `purchase/service.py`, `assistant/service.py`, `identity/service.py`, `masterdata/service.py`, `knowledge/retrieval.py` |
| Domain rules（纯函数） | `engine/rules.py`, `engine/planner.py`, `assistant/intents.py`, `assistant/policy.py` |
| Adapter（外部服务） | `assistant/cloud.py`（boto3 AgentCore） |
| Configuration | `core/config.py`, `alembic.ini`, `pyproject.toml` |
| Middleware | `core/errors.py`（`require_json_body`、异常处理） |
| Repository/DAO | 无独立层；服务函数直接用 SQLAlchemy `select` |
| Migration | `migrations/versions/u1/0001_core.py`, `u3/0002_purchase.py`, `phase2/0003_assistant_draft_trace.py` |
| Static data | `knowledge/catalog.json`, `knowledge/scenarios.json` |
| Test | `tests/**`，`agentcore/tests/` |

## 代码约定

- 每个后端模块导出 `router`，在 `main.py` 用 `include_router(..., prefix="/api/v1")` 挂接。
- 服务函数第一个参数是 `db: Session`，只 `flush` 不 `commit`；路由处理函数在动作完成后 `db.commit()`。
- 只抛 `app.core.errors.AppError(http_status, code, message, details)`，统一错误体 `{"error": {"code", "message", "details"}}`。
- 当前用户通过依赖 `identity.deps.current_user`；权限用 `identity.service.require_role`。
- 写请求必须 `Content-Type: application/json`（`require_json_body` 中间件，防跨站简单请求）。
- 所有时间带时区（`+08:00` 业务时区 `engine.rules.BUSINESS_TZ`）；金额用 `Decimal`。
- 前端：页面在 `src/app/**/page.tsx` 只组合 `AppShell` 与 `features/*` 视图；接口调用集中在 `lib/endpoints.ts`；测试与源码同目录 `*.test.tsx`；交互元素带 `testId`。
- 注释和用户可见文本为中文；标识符为英文。
