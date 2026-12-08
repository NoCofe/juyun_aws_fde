# 测试结果：栖木采购系统一期

## 第 2 次运行（当前结果）

运行时间：2026-12-08 21:05（+08:00），代码版本 `main` 4a4fe72（快进合入 `fix/phase1-test-coverage`）。运行环境：macOS，Python 3.12.8，Node.js 24。依赖用 `npm --prefix qimu-procurement/frontend ci` 按锁文件重新安装。

### 构建和全部测试

| 命令 | 退出码 | 结果 |
|-|-|-|
| `bash qimu-procurement/scripts/verify.sh` | 0 | 见下 |

`verify.sh` 依次执行：

- 后端：`uv run ruff check .` 通过；`uv run mypy app` 通过（32 个文件）；`uv run --locked pytest tests -q --cov=app --cov-fail-under=80`，**83 通过**，行覆盖率 **92.91%**（1551 行中 1441 行），达到 80%。
- 前端：`npm run lint` 通过；`npm run typecheck` 通过；`npm run test:coverage`（`vitest run --coverage`，`vitest.config.ts` 中 `thresholds.lines: 80`），21 个文件、**101 通过**，行覆盖率 **97.82%**（780 行中 763 行），达到 80%；`next build` 通过（14 个页面）。
- 最后一行 `== 验证通过（2 部分） ==`。

### 单元测试

| 单元 | 命令 | 结果 |
|-|-|-|
| U1 后端核心 | 单元测试说明中的命令（tests/core、identity、masterdata） | 第 1 次运行 29 通过；本次 U1 代码和测试没有变化，包含在全量 83 个中，全部通过 |
| U2 补货计算 | 单元测试说明中的命令（tests/engine） | 第 1 次运行 18 通过；本次没有变化，包含在全量 83 个中，全部通过 |
| U5 Web 前端 | `npm --prefix qimu-procurement/frontend run test`；覆盖率用同一套测试的 `test:coverage` | 101 通过（`verify.sh` 中运行） |
| U3 采购单、U4 模拟和验收 | 没有单元测试说明（代码生成已跳过） | 包含在全量 83 个中，全部通过 |

### 验收场景

全量 pytest 包含 `tests/acceptance/test_phase1.py` 的 22 个一期场景：**22/22 通过**；9 个安全场景（AC-03、AC-05、AC-08、AC-15、AC-17、AC-18、AC-20、AC-21、AC-23）**全部通过**。AC-04、AC-11、AC-13 属于二期。计算结果对照 `test-data/answer_key/` 精确比较。

### 覆盖率

| 范围 | 行覆盖率 | 门槛 | 结论 |
|-|-|-|-|
| 后端 `app/` | 92.91% | 80% | 达到 |
| 前端 `src/`（包括没有被测试导入的实现文件） | 97.82% | 80% | 达到 |
| 全项目合计 | 约 94.55%（2331 行中 2204 行） | - | 参考 |

覆盖率范围由 `vitest.config.ts` 的 `coverage.include: src/**/*.{ts,tsx}` 决定，只排除测试文件和类型声明文件，没有排除业务页面。`pytest --cov=app` 覆盖整个 `app/`。

### 浏览器检查

前端测试都在 jsdom（DOM 模拟环境）中运行，不是真实浏览器。同事在 `verification-report.md` 中记录了用 Chromium 加生产构建做过联调，本次没有重新运行。

### 失败项

无。

## 第 1 次运行（2026-12-08 20:47，`main` 6803540）

构建、单元测试和 22 个验收场景全部通过；80% 行覆盖率没达到：后端 93%，前端 46.02%（780 行中 359 行）。处理方式：由团队在 `fix/phase1-test-coverage` 分支上补了 59 个前端测试，并在 `verify.sh` 中加入前后端 80% 覆盖率检查（见 `coverage-remediation.md`），没有改业务代码；之后进行第 2 次运行。这次修复在构建测试阶段内完成，没有回到代码生成。

## Loop-Back Log

（尚无）
