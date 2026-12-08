<!-- INVARIANT: examples are single-line HTML comments so a fresh template parses to total=0 (MEMORY_EMPTY). Do NOT un-comment or split across lines. t100 guards this. -->
> This file is kept up to date automatically while the stage runs.

## Interpretations

- 2026-12-08T05:19:29Z — 代码位置已定：新采购系统代码放在工作区根目录下的新文件夹 qimu-procurement/；fde-practice 是之前的练习项目，与本次无关。用户说明这是本次培训的正式项目，属于实现位置决定，留给 Code Generation 使用，不写进意图文档。
<!-- example: 2026-05-29T10:14:32Z — chose REST over GraphQL; the consuming team only needs CRUD, revisit if subscriptions land -->

## Deviations
<!-- example: 2026-05-29T10:14:32Z — skipped the optional caching layer the stage prose suggested; the dataset is small enough that it adds risk -->

## Tradeoffs

- 2026-12-08T05:19:29Z — 用户问数据库用 SQLite 还是 MySQL。这是技术选型，不写进意图文档；已在对话中给出取舍（部署到 AWS 选 RDS MySQL，只在本地跑则 SQLite 加 ORM），最终在 Domain Design 或 NFR 阶段定。不用 Redshift 已由用户确认。
<!-- example: 2026-05-29T10:14:32Z — picked TDD over BDD this run; the team is unit-first and the domain is well-understood -->

## Open questions

- 2026-12-08T05:19:29Z — 用户贴入业务同学用 Amazon Quick 写的需求说明，并提醒不能全信。文档按「Quick 入口 + AgentCore 助手」写，与用户定的「第一期 Web 系统、第二期 AI 助手」有冲突，已追加 Q10 到 Q14 确认入口、功能分期、模拟数据来源、交付约束和工期。文档内容只在用户确认后才写进意图文档。
<!-- example: 2026-05-29T10:14:32Z — confirm the retention window with compliance before the next stage hardens the schema -->
