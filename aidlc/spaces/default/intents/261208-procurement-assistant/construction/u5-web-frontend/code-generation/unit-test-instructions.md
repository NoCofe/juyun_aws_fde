# 单元测试说明：U5 u5-web-frontend

## 测试框架

- Vitest、@vitest/coverage-v8、@testing-library/react、@testing-library/jest-dom、jsdom，配置在 `qimu-procurement/frontend/vitest.config.ts`
- 依赖通过 `npm --prefix qimu-procurement/frontend ci` 安装

## 运行本单元的测试（从工作区根目录执行）

```bash
npm --prefix qimu-procurement/frontend run test
```

（`test` 脚本为 `vitest run`，只运行 `qimu-procurement/frontend/src` 下本单元的测试。）

## 测试范围（Minimal 策略：每个组件至少一个正常路径测试）

| 测试 | 覆盖 |
|-|-|
| 金额字符串显示千分位 | NFR2、FR4.1 |
| 状态标签同时有文字和图标 | NFR6 |
| 统一错误格式解析成 ApiError | C4 |
| 登录页渲染和错误提示 | FR1.1 |
| 补货卡片显示状态和下一步按钮 | FR3.1 |
| 数量输入不能超过建议数量 | FR6.1 |
| 未登录跳转、角色白名单和会话失效 | 登录、权限及禁止请求未授权数据 |
| 生成草稿、数量调整、保存版本、采购单状态 | 成功、拒绝和可重试失败 |
| 待审批列表、批准、驳回及审计查询 | 驳回理由必填、后端决定、权限保护 |
| 模拟同步、日期、WMS 行导入和恢复 | 请求契约、显式确认、失败提示 |
| 对话框键盘操作和焦点还原 | Tab、Shift+Tab 和 Escape |

## 覆盖率目标

`npm --prefix qimu-procurement/frontend run test:coverage` 运行同一套测试，测量
`src/` 内 TypeScript 实现（含未被导入的文件），前端行覆盖率低于 80% 时返回非零。
普通 `test` 命令不收集覆盖率。Build and Test 使用
`bash qimu-procurement/scripts/verify.sh` 同时检查前后端门槛和生产构建。

## 模拟和测试数据

接口调用在测试中用 Vitest 的 `vi.fn` 替换 `fetch`；示例数据来自 `src/mocks/`，结构与契约 C4 一致。
