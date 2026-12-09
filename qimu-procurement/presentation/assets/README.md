# 评审演示素材

| 素材 | 来源与范围 |
| --- | --- |
| agentcore-trends.jpg | 团队提供的 AWS AgentCore「趋势和分布」截图。所示窗口有 6 个会话、8 条跟踪、133 个 span，平均延迟 1.6 秒，P90 为 4.1 秒。 |
| agentcore-span-tree.jpg、agentcore-staging-trace.jpg | 同一张 STAGING 跟踪详情截图的两个裁切。页内突出调用树，点图显示跟踪摘要及模型明细。跟踪 6b18caef… 共 7 个 span，总耗时 1.42 秒；Nova 2 Lite 模型子调用为 1.29 秒。两份均已裁去控制台账号栏。 |
| agent-runs-page.png | 2026-12-09 登录灰度站后，从会话 a9a33a0e-ff93-4374-b91a-e509b39b7566 截取会话摘要。 |
| agent-run-steps.png | 同一会话实际显示的 4 个模型、工具及守卫步骤。页面截图保留原应用显示的时间和单位。 |
| cloudwatch-canary.png | 项目 CloudWatch Synthetics 巡检 qimu-p2-site，SuccessPercent 监控图。时间窗 2026-12-09 11:00–12:50（UTC+8），查询有 6 个数据点。 |
| cover.jpeg、juyun-logo-*.png | 聚云演示模板的封面背景和品牌标志。 |

两轮任务回放另取 v5 正式评估的 MT-01。云端耗时和调用次数取 operation/observability-setup/log-queries.md 的记录。不同来源的样本在放映页分别标注。

## 产品界面

以下截图使用灰度版本的产品界面与独立演示库。培训快照、评估记录和线上观测证据在投屏页分别标明。

| 文件 | 画面 |
| --- | --- |
| product-overview.png、product-plan.png | 林悦的今日补货工作台、北岸布艺三行补货方案，业务日 2026-12-07。 |
| product-chat-plan.png、product-chat-draft.png | 产品聊天界面回放 v5 正式结果 MT-01 的两轮用户问题和原始答复。 |
| product-draft.png、product-confirm.png | 北岸布艺 8,060 元草稿与本人的确认弹窗，单号 QM-20261207-0001。 |
| product-approval.png、product-audit.png | 山川家具 50,420 元单据，经理批准前的页面和批准后的审计表关键列，单号 QM-20261207-0002。 |
