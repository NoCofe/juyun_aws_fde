# 代码生成计划：U5 u5-web-frontend（Web 前端）

## Summary

- Builds: Next.js（App Router、TypeScript）前端，页面 S0 到 S7，宜家风格，只有中文，按接口契约 C4 调用后端
- Touches: `qimu-procurement/frontend/`
- Tests: 约 6 个 Vitest 加 React Testing Library 测试（金额格式、状态标签、接口错误解析、登录页、补货卡片、数量输入上限）

## 依据

- 草图：`ideation/rough-mockups/wireframes.md`（S0 到 S7、设计原则、通用状态）、`user-flow.md`、`images/today-overview.png`
- 接口契约：`inception/contract-design/contract-summary.md` 第 2 节（枚举、金额字符串、错误格式）、第 6 节 C4 和补充规则
- 单元说明：`inception/units-generation/unit-of-work.md` U5
- 需求：`inception/requirements-analysis/requirements.md` FR1.1、FR1.2、FR3–FR9、FR12.2、FR13、NFR6、NFR7

## 独立开发说明

U5 与 U1、U2 同时开发，后端未就绪。页面按契约 C4 的结构开发；开发时可用 `src/mocks/` 中按契约写的示例数据（只在 `NEXT_PUBLIC_QM_USE_MOCKS=1` 时启用）。不含业务规则，以后端返回为准。

## 步骤

- [x] Step 1：项目结构：运行 `npx create-next-app@latest qimu-procurement/frontend --typescript --eslint --app --src-dir --no-tailwind --import-alias "@/*" --use-npm`；`next.config.ts` 配置 `/api/:path*` 转发到 `QM_BACKEND_URL`（默认 `http://127.0.0.1:8000`）；`.env.example`；加入 Prettier 配置。
- [x] Step 2：测试运行器：安装 vitest、@vitejs/plugin-react、jsdom、@testing-library/react、@testing-library/jest-dom；`vitest.config.ts`；`package.json` 增加 `test`（`vitest run`）、`typecheck`（`tsc --noEmit`）脚本；运行 `unit-test-instructions.md` 中的命令。
- [x] Step 3：宜家风格设计基础：`src/styles/tokens.css`（宜家蓝 #0058A3、宜家黄 #FFDB00、正文 #111111、次要 #484848、状态色、间距 4/8/16/24/32/48、圆角、字号四级）、全局样式、内容最大宽度 1280px、胶囊形按钮、卡片、表格、焦点框；`src/components/` 的 TopNav（按角色菜单）、Button、Card、StatusBadge（图标加文字）、Money、Table、Dialog（焦点在框内、Esc 关闭）、Alert、Skeleton、EmptyState、ErrorState、ForbiddenState。（NFR6、NFR7）
- [x] Step 4：接口客户端：`src/lib/api.ts`（`fetch` 封装，`credentials: "include"`，写请求 `Content-Type: application/json`，解析统一错误格式成 `ApiError`，401 跳转登录）；`src/lib/types.ts`（按契约 C4 的 schema：User、Overview、Plan、Order、AuditEvent 等）；`src/lib/labels.ts`（状态、行类型、作废原因、不补货原因、三个选项的中文）；`src/lib/format.ts`（金额字符串显示千分位）；`src/mocks/`（示例数据）。（C4）
- [x] Step 5：为 Step 3、Step 4 写并运行测试：金额格式、状态标签有文字和图标、错误解析。
- [x] Step 6：页面：
  - S0 `/login`：账号密码、错误提示、登录后按角色进入首页（FR1.1、FR1.2）
  - S1 `/replenishment`：数据截至时间、过期提示、供应商卡片（合计、起订额和下一条、状态、需经理审批标签、下一步按钮）、今天不补货的商品及原因（FR3.1–FR3.4）
  - S2 `/replenishment/[supplierId]`：方案表（类型、理由）、生成草稿按钮、凑不够时显示差额和三个选项且无生成按钮、停产商品置灰标注、上一张单的驳回原因（FR4.1、FR4.3、FR2.8、FR5.1、FR5.2、FR5.6）
  - S3 `/orders/[poNo]`（草稿）：数量输入（上限为建议数量）、删除凑单行、最多还能减少金额、保存、本人确认对话框（显示判定金额和结果）、失效提示、已作废只读（FR6、FR7）
  - S4 `/orders`：我的采购单、状态、驳回原因和重新生成、未录入 WMS 提醒（FR9）
  - S5 `/approvals` 和审批详情：待审批列表（含采购员姓名）、批准、驳回原因必填（FR8）
  - S6 `/audit`：按单号查询审计记录（FR12.2）
  - S7 `/simulation`：当前同步时间和检查日、模拟同步、设置检查日、导入 WMS 行（外部单号、商品、数量）、恢复初始数据确认（FR13）
  - 每个页面有加载、空、错误、没有权限状态；交互元素加 `data-testid`。
- [x] Step 7：为 Step 6 写并运行测试：登录页渲染和错误提示、补货卡片渲染状态和按钮、数量输入不能超过建议数量。
- [x] Step 8：检查：运行 `npm --prefix qimu-procurement/frontend run lint`、`npm --prefix qimu-procurement/frontend run typecheck`、Prettier 格式化；`qimu-procurement/frontend/README.md`（安装、环境变量、`npm run dev`）。
- [x] Step 9：写 `code-summary.md`、`source-manifest.json`、`traceability.json`。

## 测试说明

团队实践写明前端暂不写自动化测试、联调时手工检查关键页面；但 Minimal 测试策略要求每个组件至少有一个正常路径的单元测试，所以这里只写约 6 个轻量测试。测试数量和运行方式见 `unit-test-instructions.md`。80% 行覆盖率下限由 Build and Test 在完整测试套件上测量。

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
