# 一期构建与验证 · 2026-12-08

| 验证 | 结果 |
| --- | --- |
| 后端 Ruff 和 mypy | 通过 |
| 后端 pytest | 83 通过；含 22/22 一期场景、其中 9/9 安全场景全部通过，无 xfail |
| 前端 ESLint、TypeScript、Vitest | 通过；39 个前端测试 |
| Next.js 生产构建 | 通过 |
| SQLite 迁移 | 升级、降级、再次升级通过；Alembic 未发现结构差异 |
| Chromium 联调 | 使用生产构建、真实 FastAPI 及独立演示库：采购员权限过滤、生成草稿后本人确认、直接提交与转审批的不同提示、经理审批和审计查询、管理员恢复初始数据均通过 |

复跑：`bash qimu-procurement/scripts/verify.sh`。独立验收命令和场景范围见
`qimu-procurement/backend/tests/acceptance/README.md`。

验收和浏览器联调使用仓库模拟数据，没有连接真实 WMS。未验证 MySQL 环境或生产部署。
二期对话助手及 AC-04、AC-11、AC-13 未纳入本次交付。
