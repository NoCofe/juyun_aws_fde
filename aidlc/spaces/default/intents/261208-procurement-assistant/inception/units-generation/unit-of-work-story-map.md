# 需求与工作单元对照

> 依据：需求规格 `inception/requirements-analysis/requirements.md`（没有用户故事阶段，按 FR 子需求逐行对照）、`unit-of-work.md`、草图 `ideation/rough-mockups/wireframes.md`。单元多于一个时用 `;` 分隔，第一个是主实现单元。

| 需求 | Units | 目录 | 说明 |
|-|-|-|-|
| FR1.1 | U1; U5 | u1-backend-core; u5-web-frontend | 登录接口；S0 登录页 |
| FR1.2 | U5 | u5-web-frontend | 按角色显示顶栏菜单 |
| FR1.3 | U1; U3 | u1-backend-core; u3-purchase-order | 权限判断函数；采购单接口调用它 |
| FR1.4 | U3 | u3-purchase-order | 按状态和审批人判断经理能看的单 |
| FR1.5 | U1; U4 | u1-backend-core; u4-simulation-acceptance | 管理员角色；模拟接口校验 |
| FR1.6 | U1; U3 | u1-backend-core; u3-purchase-order | 身份只取会话；越权不返回数据 |
| FR2.1 | U2 | u2-replenishment-engine | |
| FR2.2 | U2 | u2-replenishment-engine | |
| FR2.3 | U2 | u2-replenishment-engine | |
| FR2.4 | U2 | u2-replenishment-engine | |
| FR2.5 | U2 | u2-replenishment-engine | |
| FR2.6 | U2 | u2-replenishment-engine | |
| FR2.7 | U2 | u2-replenishment-engine | |
| FR2.8 | U2 | u2-replenishment-engine | |
| FR2.9 | U2 | u2-replenishment-engine | |
| FR2.10 | U2; U3 | u2-replenishment-engine; u3-purchase-order | 在途合并；U3 提供本系统在途行 |
| FR2.11 | U2 | u2-replenishment-engine | |
| FR3.1 | U3; U5 | u3-purchase-order; u5-web-frontend | 总览接口；S1 页面 |
| FR3.2 | U3; U5 | u3-purchase-order; u5-web-frontend | 数据时点和过期提示 |
| FR3.3 | U2; U5 | u2-replenishment-engine; u5-web-frontend | 不补货原因 |
| FR3.4 | U2; U5 | u2-replenishment-engine; u5-web-frontend | 当前和下一条起订额 |
| FR4.1 | U2; U5 | u2-replenishment-engine; u5-web-frontend | 行类型和理由；S2 页面 |
| FR4.2 | U2 | u2-replenishment-engine | 对照标准答案 |
| FR4.3 | U3; U5 | u3-purchase-order; u5-web-frontend | 停产商品拒绝 |
| FR5.1 | U3; U5 | u3-purchase-order; u5-web-frontend | 生成草稿；S2 按钮 |
| FR5.2 | U3; U5 | u3-purchase-order; u5-web-frontend | 凑不够不能生成 |
| FR5.3 | U3 | u3-purchase-order | 固定最初建议合计 |
| FR5.4 | U3 | u3-purchase-order | 草稿唯一、旧草稿作废 |
| FR5.5 | U3; U4 | u3-purchase-order; u4-simulation-acceptance | 同步后作废前一天草稿 |
| FR5.6 | U3; U5 | u3-purchase-order; u5-web-frontend | 驳回后重新生成 |
| FR6.1 | U3; U5 | u3-purchase-order; u5-web-frontend | 只能减少；S3 输入框 |
| FR6.2 | U3; U5 | u3-purchase-order; u5-web-frontend | 最多还能减少的金额 |
| FR6.3 | U3 | u3-purchase-order | 版本 |
| FR6.4 | U3 | u3-purchase-order | 判定金额 |
| FR7.1 | U3; U5 | u3-purchase-order; u5-web-frontend | 本人确认；确认对话框 |
| FR7.2 | U3 | u3-purchase-order | 6 项核对 |
| FR7.3 | U3; U5 | u3-purchase-order; u5-web-frontend | 已提交或待审批 |
| FR7.4 | U3 | u3-purchase-order | 重复确认只算一次 |
| FR8.1 | U3; U5 | u3-purchase-order; u5-web-frontend | S5 待审批 |
| FR8.2 | U3; U5 | u3-purchase-order; u5-web-frontend | 批准、驳回 |
| FR9.1 | U3; U5 | u3-purchase-order; u5-web-frontend | S4 我的采购单 |
| FR9.2 | U3; U5 | u3-purchase-order; u5-web-frontend | 未录入 WMS 提醒 |
| FR10.1 | U3 | u3-purchase-order | 本系统在途 |
| FR10.2 | U3; U1 | u3-purchase-order; u1-backend-core | 按 WMS 行实时判断已录入 |
| FR10.3 | U3 | u3-purchase-order | 已入 WMS 状态 |
| FR10.4 | U1; U2 | u1-backend-core; u2-replenishment-engine | 检查日与同步时间分开 |
| FR11.1 | U3 | u3-purchase-order | 拦截 |
| FR11.2 | U3; U1 | u3-purchase-order; u1-backend-core | 后端校验 |
| FR12.1 | U3 | u3-purchase-order | 审计写入 |
| FR12.2 | U3; U5 | u3-purchase-order; u5-web-frontend | 审计查询；S6 页面 |
| FR13.1 | U4; U5 | u4-simulation-acceptance; u5-web-frontend | 设置同步时间和检查日；S7 页面 |
| FR13.2 | U4; U5 | u4-simulation-acceptance; u5-web-frontend | 导入 WMS 行 |
| FR13.3 | U4; U5 | u4-simulation-acceptance; u5-web-frontend | 恢复初始数据 |
| FR14.1 | U1 | u1-backend-core | 表结构和导入 |
| FR14.2 | U1 | u1-backend-core | 数据需求已写在 `test-data/data-requirements.md` |
| FR14.3 | U1; U2; U4 | u1-backend-core; u2-replenishment-engine; u4-simulation-acceptance | 初始数据复现标准答案 |

## 跨单元的需求

- 权限（FR1.3、FR1.6、FR11.2）：U1 提供判断函数，U3 和 U4 在每个接口调用。
- 在途（FR2.10、FR10.x）：U1 提供 OPEN WMS 在途汇总和 WMS 行查询，U3 提供本系统在途行，U2 合并计算。
- 页面（S0 到 S7）：全部由 U5 实现；每个页面对应的接口由 U1、U3、U4 提供。

## 页面归属

`wireframes.md` 的 8 个页面（S0 到 S7）、顶栏导航、确认对话框和驳回原因对话框都由 U5 构建。

## 各单元内部顺序

- U1：项目配置和数据库 → 表和迁移 → 数据导入和恢复 → 登录和会话 → 权限函数 → 主数据查询。
- U2：数据结构 → 补货判断和补货量 → 起订额选取 → 凑单候选、排序、加量 → 凑不够选项 → 不补货原因和理由文字。
- U3：总览和方案接口 → 生成草稿 → 减少数量 → 本人确认 → 审批 → 我的采购单和已入 WMS → 审计。
- U4：模拟接口 → 刷新函数挂接 → 验收测试。
- U5：布局和登录 → S1、S2 → S3 → S4、S5 → S6、S7。

## 覆盖检查

- 56 条 FR 子需求都有对应单元。
- 每个单元都至少对应一行：U1、U2、U3、U4、U5 均有。
