# 构建与测试总结：栖木采购系统一期

## 构建状态

构建通过：在 `main` 4a4fe72 上运行 `bash qimu-procurement/scripts/verify.sh`，退出码 0。前置条件和命令见 `build-instructions.md`，结果明细见 `test-results.md`（第 2 次运行）。

## 测试类型

测试策略为 Minimal，没有生成额外的集成、性能、安全测试说明。实际运行的测试：

- 后端 pytest 83 个：U1、U2 单元测试，U3 采购单接口测试，22 个一期验收场景和模拟接口回归
- 前端 Vitest 101 个（jsdom）：组件、页面路由、草稿、采购单、审批、审计、模拟入口、对话框键盘操作
- 静态检查：Ruff、mypy、ESLint、TypeScript；生产构建 `next build`

U3 采购单和 U4 模拟验收由团队在 `phase1-completion` 分支上开发，工作流中的代码生成已跳过，所以没有这两个单元的代码计划和单元测试说明；它们的代码由全量 pytest 和 22 个验收场景覆盖。

## 覆盖率预期

Testing Contract（mvp 方案）要求 80% 行覆盖率；团队实践写明第一期不设覆盖率下限。按叠加规则两者都适用，所以按 80% 检查。`verify.sh` 现在对前端和后端分别检查 80%，低于时退出码非零。

## Target Verification Matrix

| Target ID | Source | Expected | Actual | Evidence | Owning Stage | Verdict |
|-|-|-|-|-|-|-|
| T-BUILD | `team.md` Testing Posture、Code Style（合并前跑格式化、检查和测试） | 检查和构建全部通过 | Ruff、mypy、ESLint、tsc、`next build` 全部通过 | `verify.sh` 退出码 0 | build-and-test | Met |
| T-UNIT | 各单元 `unit-test-instructions.md` | 各单元测试全部通过 | 后端 83、前端 101 全部通过 | `test-results.md` 第 2 次运行 | build-and-test | Met |
| T-AC-PASS | `team.md` Testing Posture；`requirements.md` NFR4 | 22 个场景至少通过 21 个 | 22/22 | `tests/acceptance/test_phase1.py`，全量 pytest 83 通过 | build-and-test | Met |
| T-AC-SAFETY | `team.md` Testing Posture；`requirements.md` NFR4 | 9 个安全场景全部通过 | 9/9 | 同上（测试名带 `safety`） | build-and-test | Met |
| T-ANSWER-KEY | `team.md` Testing Posture；`requirements.md` NFR2 | 与 `test-data/answer_key/` 逐行、逐金额完全一致 | 一致 | AC-01、AC-09、AC-16 和 `tests/engine/test_planner.py` | build-and-test | Met |
| T-COVERAGE-80 | U1、U2、U5 `code-generation-plan.md` 的 Testing Contract（scope_floor） | 行覆盖率不低于 80% | 后端 92.91%；前端 97.82%；全项目约 94.55% | `verify.sh` 中 `--cov-fail-under=80` 和 Vitest `thresholds.lines: 80` 都通过，退出码 0 | build-and-test | Met |
| T-CI | Testing Contract（scope_floor：合并前在 CI 运行测试） | 合并前在 CI 运行 | 不适用 | `aidlc-state.md` 中 ci-pipeline 为 SKIP | build-and-test | N/A（the plan runs no CI Pipeline） |
| T-PERF | `requirements.md` NFR8 | 第一期不设性能指标 | 不适用 | NFR8 原文 | build-and-test | N/A（第一期没有性能指标） |
| T-COST | `requirements.md` NFR9 | 部署后每月低于 100 美元 | 不适用 | NFR9 原文：第一期本地运行不涉及 | build-and-test | N/A（第一期不部署） |

## 就绪评估

- **可构建**：是。
- **可测试**：是，全部测试命令通过，覆盖率达到 80%。
- **可交付（本地）**：是，22 个验收场景和 9 个安全场景全部通过。
- **浏览器**：前端测试只在 jsdom 中运行，本次没有在真实浏览器中检查页面（同事记录过 Chromium 联调，本次没有重跑）。

## 已知限制

- U3、U4 没有代码计划、单元测试说明和单元评审记录；它们的需求在工具里没有单元记录，见 `cross-unit-traceability.md`。
- 没有验证 MySQL 环境和 AWS 部署；没有连接真实 WMS。
- `app/seed/__main__.py`（命令行入口）没有测试覆盖。
