# 代码生成总结：U5 u5-web-frontend（Web 前端）

## 做了什么

在 `qimu-procurement/frontend/` 用 Next.js 16（App Router、TypeScript、React 19）实现第一期 Web 前端，页面 S0 到 S7，宜家风格，只有中文。页面只调用契约 C4 的后端接口（`/api/v1`），不含业务规则：金额、是否达标、是否需要审批、能否保存或确认都以后端返回为准。后端未就绪时可设 `NEXT_PUBLIC_QM_USE_MOCKS=1` 使用 `src/mocks/` 的示例数据看页面。

## 主要实现决定

- **转发和会话**：`next.config.ts` 把 `/api/:path*` 转发到 `QM_BACKEND_URL`（默认 `http://127.0.0.1:8000`），浏览器只访问同源地址，HttpOnly Cookie `qm_session` 正常携带；前端不保存令牌。
- **接口客户端** `src/lib/api.ts`：`credentials: "include"`；写请求一律带 `Content-Type: application/json` 和 JSON 请求体（没有请求体的写接口发 `{}`，满足契约的防跨站规则）；非 2xx 统一解析成 `ApiError`（status、code、message、details），不是统一格式时按状态码给中文说明；网络不通时为 `NETWORK_ERROR`；401 时发出浏览器事件，`SessionProvider` 收到后清空登录状态并跳到登录页。
- **登录状态** `src/lib/session.tsx`：页面加载时调 `/auth/me`；`AppShell` 负责顶栏、未登录跳转和按角色显示「没有权限」，权限仍以后端 403 为准。
- **数据读取** `src/lib/useApiData.ts`：每个页面统一的加载中、错误、重新加载；「加载中」由最近完成的请求推出，不在 effect 里同步改状态（满足 React Hooks 新的检查规则）。
- **显示** `src/lib/format.ts`：金额只做字符串处理加千分位（`"8060.00"` 显示为 `8,060.00`），不转浮点数；时间按后端给的时区显示到分钟。`src/lib/labels.ts` 放全部枚举的中文、状态标签的图标和色调、按角色的菜单和首页。
- **页面状态**：每个页面有加载（骨架）、空、错误（红色图标加文字，不显示错误代码）、没有权限（不显示任何业务数据）状态；交互元素都有 `data-testid`。
- **草稿（S3）**：数量输入上限是建议数量，改大时改回上限并提示「只能减少，不能增加」；只有 `removable` 的凑单行有「删除此行」；有未保存修改时不能确认；保存被拒时显示后端原因（例如「最多只能减少 60.00 元」）；409 `DRAFT_INVALID` 显示「草稿已失效，请重新生成」和原因，并给出重新生成链接；已作废草稿只读并显示灰条。
- **确认对话框**：显示判定金额；确认结果（直接提交或转经理审批）按后端返回的状态显示。确认前的说明文字写的是「判定金额超过 50,000 元时转采购部经理审批，否则直接提交」，只是说明，前端不据此判断。
- **可访问性（NFR6）**：状态都是图标加文字；对话框打开时焦点在框内，Tab 不跑出框，Esc 关闭，关闭后焦点回原处；表单都有标签；焦点框清晰；文字和状态色对比度按 4.5:1 选色。
- **宜家风格（NFR7）**：`src/styles/tokens.css` 定义宜家蓝 #0058A3、宜家黄 #FFDB00（只用于「需经理审批」标签和过期提示条）、正文 #111111、次要 #484848、状态色、间距 4/8/16/24/32/48、圆角、四级字号；内容最大宽度 1280px；胶囊形按钮；供应商卡片桌面三列。

## 文件

全部在 `qimu-procurement/frontend/` 下（完整清单见 `source-manifest.json`）：

| 目录或文件 | 内容 |
|-|-|
| `package.json`、`package-lock.json`、`tsconfig.json`、`eslint.config.mjs`、`AGENTS.md`、`src/app/favicon.ico` | `create-next-app` 生成；`package.json` 增加 `typecheck`、`test`、`format`、`format:check` 脚本和测试、格式化依赖 |
| `next.config.ts`、`.env.example`、`.gitignore`、`.prettierrc.json`、`.prettierignore` | 转发配置、环境变量示例、Prettier 配置；`.gitignore` 放行 `.env.example` |
| `vitest.config.ts`、`vitest.setup.ts` | Vitest（jsdom、React 插件、`@` 路径别名、jest-dom 匹配器） |
| `README.md` | 安装、环境变量、`npm run dev`、检查和测试命令、页面和目录说明 |
| `src/app/` | 路由：`/`、`/login`、`/replenishment`、`/replenishment/[supplierId]`、`/orders`、`/orders/[poNo]`、`/approvals`、`/approvals/[poNo]`、`/audit`、`/simulation`；`layout.tsx`、`globals.css` |
| `src/components/` | AppShell、TopNav、Button（含 ButtonLink）、Card、StatusBadge、Money、Table、Dialog、Alert、Skeleton、States（EmptyState、ErrorState、ForbiddenState）、Icon |
| `src/features/` | auth（LoginForm）、replenishment（OverviewView、SupplierCard、PlanView、DataFreshness、MoaText、NotReplenishedList）、orders（DraftEditor、QtyInput、ConfirmDialog、OrderDetailView、OrderParts、MyOrdersView）、approvals（PendingApprovalsView、ApprovalDetailView）、audit（AuditView）、simulation（SimulationView） |
| `src/lib/` | api、endpoints、types、labels、format、errorText、session、useApiData |
| `src/mocks/` | `data.ts`（按契约类型写的示例数据和构造函数）、`handlers.ts`（与 `fetch` 同签名的示例接口） |
| `src/styles/` | `tokens.css`、`components.css` |

## 测试

命令（工作区根目录）：`npm --prefix qimu-procurement/frontend run test`。6 个测试文件、27 个测试，全部通过。

| 测试文件 | 覆盖 | 结果 |
|-|-|-|
| `src/lib/format.test.ts` | 金额千分位、负数、空值和不合法输入；时间显示 | 4 通过 |
| `src/components/StatusBadge.test.tsx` | 7 个单据状态都有中文和图标；未达起订额带差额和警告图标 | 8 通过 |
| `src/lib/api.test.ts` | 统一错误格式解析；非统一格式按状态码说明；请求带 Cookie 和 JSON 请求头、409 抛出 ApiError；网络错误 | 4 通过 |
| `src/features/auth/LoginForm.test.tsx` | 渲染和自动焦点；登录成功回调；401 显示「账号或密码不正确」；空输入不发请求 | 4 通过 |
| `src/features/replenishment/SupplierCard.test.tsx` | 达标卡片的合计、起订额和下一条、状态、按钮；未达标差额和处理选项；需经理审批标签和草稿入口 | 3 通过 |
| `src/features/orders/QtyInput.test.tsx` | 上限和标签；改小接受；改大改回上限并提示；负数不接受 | 4 通过 |

其他检查：

- `npm --prefix qimu-procurement/frontend run lint`：0 错误、0 警告。
- `npm --prefix qimu-procurement/frontend run typecheck`：通过。
- `npm --prefix qimu-procurement/frontend run format`：已格式化。
- `next build`（计划外的额外检查）：通过，13 个路由。
- `aidlc engine swarm check u5-web-frontend --show-output`（运行 `bash qimu-procurement/scripts/verify.sh`）：`"converged":true`。

写了但这一阶段没有执行的测试：没有。没有测量覆盖率：mvp 方案的 80% 行覆盖率由 Build and Test 在完整测试套件上测量；第一期不启用 CI，所以「合并前在 CI 运行」这一项没有执行。页面没有和真实后端联调（后端 U1、U3、U4 同时在开发），按团队实践在联调时手工检查关键页面。

## 与计划的不同

1. **脚手架命令**：在计划的 `create-next-app` 参数之外加了 `--no-turbopack --yes`，避免命令停下来交互提问；生成结果与计划一致。脚手架默认开启的 `cacheComponents`、`partialPrefetching` 保留，为此在根布局用 `<Suspense>` 包住页面（页面在浏览器端读取路由参数），`next build` 才能通过。
2. **`@types/node`**：从脚手架给的 `^20` 改为 `^24`（本机 Node.js 24）；`^20` 与 Vitest 5 的可选依赖冲突，`npm install` 失败。
3. **多装的依赖**：除计划列出的测试包外，还装了 `@testing-library/dom`（`@testing-library/react` 16 要求同时安装）和 `prettier`（Step 8 的 Prettier 格式化需要），并增加 `format`、`format:check` 脚本。
4. **删除的脚手架文件**：删除了用不到的 `src/app/page.module.css` 和 `public/` 下 5 个示例图标（都是本次脚手架生成、从未提交过的文件）。
5. **计划之外的小文件**：`src/lib/endpoints.ts`（各接口调用函数）、`src/lib/errorText.ts`（错误的中文说明）、`src/lib/session.tsx`、`src/lib/useApiData.ts`、`src/components/AppShell.tsx`、`src/components/Icon.tsx`；EmptyState、ErrorState、ForbiddenState 放在同一个文件 `src/components/States.tsx`。页面内容按功能放在 `src/features/`，路由文件只负责取参数和角色检查。
6. **S7 区块顺序**：线框是三个区块，计划还有「设置检查日」，所以页面是四个区块：模拟同步、设置检查日、导入 WMS 行、恢复初始数据。同步时间输入按北京时间，提交时加上 `+08:00`。
7. **契约补充字段**：按契约第 6 节补充规则使用了 `moas_applied`（S1 显示「我负责的供应商起订额」表）、Plan 的 `not_replenished`、Order 的 `buyer_name`、`approver_name` 和 AuditEvent 的 `actor_name`，都按可选字段处理，没有时退回编号。
8. **traceability.json**：计划要求用 `aidlc engine sensor-traceability ... --write-upstream` 在副本里生成，但在副本目录运行时被本子代理的权限规则拒绝（两次），所以按 `unit-of-work-story-map.md` 中 U5 负责的 FR 子需求和计划列出的 NFR6、NFR7 手写，每行指向一个实现文件。需要时请主流程重新运行该命令校验。
9. **vitest 配置警告**：Vite 提示 `vitest.config.ts` 在 CommonJS 包里使用 ESM 语法（将来的 `configLoader: 'native'` 不支持）。按计划保留文件名 `vitest.config.ts`，现在不影响运行；以后可改名为 `vitest.config.mts`。
