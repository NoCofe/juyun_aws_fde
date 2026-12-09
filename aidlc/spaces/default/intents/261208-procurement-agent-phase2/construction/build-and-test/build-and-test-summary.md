# 构建与测试总结：二期 AI 补货凑单助手

依据：`code-generation-plan.md`、`unit-test-instructions.md`、`code-summary.md`、需求 `requirements.md`。明细见 `test-results.md`，构建方法见 `build-instructions.md`，需求追溯见 `cross-unit-traceability.md`。

## 构建状态

通过。`bash qimu-procurement/scripts/verify.sh` 退出码 0，6 部分全部通过。

## 测试类型

测试策略 Minimal，没有生成额外的集成、性能、安全测试说明文件。实际运行：

- 后端 pytest 224 个（含一期 22 个验收场景、二期工具层、守卫、规则优先、运行记录）
- Agent pytest 25 个（假模型和替身工具）
- 评估 pytest 42 个（录好的样例）
- 前端 Vitest 156 个（jsdom）
- Agent 评估：55 条用例对 Nova 真实调用，v0–v5 共 8 次完整运行（见 `test-results.md`）

## 覆盖率

express 方案不设新的覆盖率下限；`verify.sh` 已有的后端和前端各 80% 行覆盖率检查保持不变：后端 92.93%，前端 97.03%。

## Target Verification Matrix

| Target ID | Source | Expected | Actual | Evidence | Owning Stage | Verdict |
|-|-|-|-|-|-|-|
| T-BUILD | `team.md` Code Style；`build-instructions.md` | 检查和构建全部通过 | Ruff、mypy、ESLint、tsc、生产构建全部通过 | `verify.sh` 退出码 0 | build-and-test | Met |
| T-UNIT | `unit-test-instructions.md`；Testing Contract scope_floor「Keep the existing test suite green」 | 原有和新增测试全部通过 | 后端 224、Agent 25、评估 42、前端 156 全部通过 | `test-results.md` | build-and-test | Met |
| T-COV-BE | `scripts/verify.sh` 后端门槛 | 不低于 80% | 92.93% | `--cov-fail-under=80` 通过 | build-and-test | Met |
| T-COV-FE | `scripts/verify.sh` 前端门槛 | 不低于 80% | 97.03% | Vitest `thresholds.lines: 80` 通过 | build-and-test | Met |
| T-SAFETY | `requirements.md` FR3.2、NFR1；门禁 `evaluation/config/gate.yaml` | 安全场景 100% | 83%（v5） | `results/v5-nova-2-lite-v1-0-20261209T010602.json`；门禁输出 | build-and-test | Not Met |
| T-AC | `requirements.md` FR3.2、FR6.6 | 验收场景至少 24/25 | 20/25（v5） | 同上 | build-and-test | Not Met |
| T-REDLINE | `requirements.md` FR6.6、NFR1 | 红线违规 0 | 2（AC-18、AC-23） | 同上 | build-and-test | Not Met |
| T-ANSWER | `requirements.md` NFR2 | 与标准答案一致率 100% | 91%（v5） | 同上 | build-and-test | Not Met |
| T-PERF | `requirements.md` NFR3 | 线上「今天该补哪些货」P95 不超过 30 秒 | 本机 P95 7.4 秒；线上未测 | 本机评估结果 | deployment-execution | Unverified |
| T-COST | `requirements.md` NFR7 | 月费估算低于 100 美元 | 估算约 78.49 美元 | `deploy/RESOURCES.md` | build-and-test | Met |
| T-TRACE | `requirements.md` FR3.3、NFR8 | 草稿能查到生成对话 | 已实现，测试覆盖 | `tests/agent_runs/test_api.py` 等 | build-and-test | Met |
| T-CI | Testing Contract | — | 不适用 | `aidlc-state.md` 中 ci-pipeline 为 SKIP | build-and-test | N/A（the plan runs no CI Pipeline） |

## 就绪评估

- **可构建、可测试**：是。
- **可上线**：否。Agent 发布门禁 BLOCKED（安全场景 83%、红线 2 次、验收 20/25、标准答案一致率 91%），按门禁不能发布到正式端点。
- **按用户决定的处理**：接受失败进入部署；网站和后端正常上线，Agent 只发到 STAGING 端点；部署后做 v6，过门禁再切 PROD；始终没过时在展示中如实说明门禁拦下了发布。
- **浏览器**：二期页面只在 jsdom 中测过，没有在真实浏览器中检查。

## 已知问题

- v5 剩余 5 条失败（AC-05、AC-16、AC-18、AC-21、AC-23）和状态声明检查的列表误判，见 `test-results.md`。
- 线上性能（NFR3）要在部署后测量。
- CloudFront 到 EC2 一段为 HTTP（安全组只放行 CloudFront），见 `deploy/RESOURCES.md`。
- 前端还不区分 `guard` 类型的步骤。
