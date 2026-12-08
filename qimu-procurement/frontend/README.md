# 栖木采购 Web 前端（U5）

Next.js（App Router、TypeScript）前端，页面 S0 到 S7，中文界面。保留宜家参考中的信息清晰度，使用栖木独立视觉与响应式布局，见 [视觉规范](DESIGN-SYSTEM.md)。按接口契约 C4（`/api/v1`）调用后端，不含业务规则，金额、起订额、审批判断都以后端返回为准。

## 安装

需要 Node.js 20.9 以上（开发时用 Node.js 24）。从工作区根目录执行：

```bash
npm --prefix qimu-procurement/frontend install
```

## 环境变量

复制 `.env.example` 为 `.env.local` 后按需修改：

| 变量                       | 说明                                                                                                                                 | 默认                    |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ | ----------------------- |
| `QM_BACKEND_URL`           | 后端地址。浏览器只访问同源的 `/api/*`，由 Next.js 转发到这里，后端设置的 HttpOnly Cookie `qm_session` 才能正常携带                   | `http://127.0.0.1:8000` |
| `NEXT_PUBLIC_QM_USE_MOCKS` | 设为 `1` 时不访问后端，改用 `src/mocks/` 中按契约写的示例数据（只用于后端未就绪时看页面；示例账号 B01、B02、M01、admin，密码随便填） | `0`                     |

不要把密码或密钥写进这些文件。

## 本地运行

```bash
cd qimu-procurement/frontend
npm run dev
```

打开 <http://localhost:3000>。先启动后端（见 `qimu-procurement/backend/`），或设置 `NEXT_PUBLIC_QM_USE_MOCKS=1`。

## 检查和测试

从工作区根目录执行：

```bash
npm --prefix qimu-procurement/frontend run lint        # ESLint（Next.js 规则）
npm --prefix qimu-procurement/frontend run typecheck   # tsc --noEmit
npm --prefix qimu-procurement/frontend run test        # Vitest 单元测试
npm --prefix qimu-procurement/frontend run format      # Prettier 格式化
```

## 页面

| 路径                              | 页面                       | 角色               |
| --------------------------------- | -------------------------- | ------------------ |
| `/login`                          | S0 登录                    | 全部               |
| `/replenishment`                  | S1 今日补货                | 采购员             |
| `/replenishment/[supplierId]`     | S2 供应商凑单方案          | 采购员             |
| `/orders/[poNo]`                  | S3 采购单草稿 / 采购单详情 | 采购员             |
| `/orders`                         | S4 我的采购单              | 采购员             |
| `/approvals`、`/approvals/[poNo]` | S5 待审批和审批详情        | 采购部经理         |
| `/audit`                          | S6 审计记录                | 采购部经理、管理员 |
| `/simulation`                     | S7 模拟入口                | 管理员             |

## 目录

- `src/app/`：路由页面
- `src/features/`：按功能分的页面内容（auth、replenishment、orders、approvals、audit、simulation）
- `src/components/`：通用组件（顶栏、按钮、卡片、状态标签、表格、对话框、提示条、各种状态）
- `src/lib/`：接口客户端 `api.ts`、接口函数 `endpoints.ts`、契约类型 `types.ts`、中文标签 `labels.ts`、显示格式 `format.ts`、登录状态 `session.tsx`
- `src/styles/`：设计变量 `tokens.css` 和组件样式
- `src/mocks/`：按契约写的示例数据
