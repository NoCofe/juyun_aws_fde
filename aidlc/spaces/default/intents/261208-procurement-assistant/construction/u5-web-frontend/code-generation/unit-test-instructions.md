# 单元测试说明：U5 u5-web-frontend

## 测试框架

- Vitest、@testing-library/react、@testing-library/jest-dom、jsdom，配置在 `qimu-procurement/frontend/vitest.config.ts`
- 依赖通过 `npm --prefix qimu-procurement/frontend install` 安装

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

## 覆盖率目标

mvp 方案的 80% 行覆盖率下限由 Build and Test 在完整测试套件上测量；本命令不设覆盖率阈值。

## 模拟和测试数据

接口调用在测试中用 Vitest 的 `vi.fn` 替换 `fetch`；示例数据来自 `src/mocks/`，结构与契约 C4 一致。
