# 实践发现依据

> 状态：已整合访谈结果。本阶段由主导 Agent `aidlc-pipeline-deploy-agent` 独立完成；协作 Agent 关闭，没有支持 Agent 的独立审阅，也没有贡献文件。

## 项目类型

全新项目（Greenfield），由用户确认（`aidlc-state.md` 中 `Project Type Source: you`）。`aidlc/spaces/default/memory/team.md` 和 `project.md` 只有空模板注释，所以这不是重跑，没有已确认的团队实践可作基线。

## 检查过的内容

| 来源 | 用途 | 结论 |
|-|-|-|
| `aidlc/spaces/default/memory/org.md` 的 Way of Working、Walking Skeleton、Testing Posture、Deployment、Code Style 五节 | 建议默认值 | 主干开发、`main` 合并、squash；按方案决定是否先做端到端主线；默认 `test-after`，`mvp` 加 80% 行覆盖率和合并前 CI；合并后部署测试环境、生产人工审批；以项目格式化和检查配置为准 |
| `.kiro/scopes/aidlc-mvp.md` | 端到端主线的方案默认 | `skeleton: on` |
| `ideation/intent-capture/intent-statement.md` | 业务目标和交付约束 | 分两期；本地不用 Docker；每月 AWS 费用低于 100 美元 |
| `ideation/feasibility/constraint-register.md` | 技术和进度约束 | C-T01 Next.js 加 Python 3.12；C-T09 结果与标准答案完全一致、可恢复初始数据；C-O01 工期；C-O02 本地跑通即算第一期完成；C-O04 代码目录和 GitHub 仓库 |
| `ideation/scope-definition/scope-document.md` 和 `intent-backlog.md` | 验收范围和并行顺序 | 第一期 22 个场景至少过 21 个、9 个安全场景全过；先定数据模型和接口约定，再并行开发 |
| `aidlc-state.md` | 运行设置 | 方案 `mvp`；Construction 多单元并行；测试策略 Standard |
| 工作区布局（`ls -a`、`.gitignore`） | 仓库结构 | 一个 git 仓库；`fde-practice/` 和 `.archify/` 被忽略；`qimu-procurement/` 尚未创建；`test-data/answer_key/` 有标准答案 CSV，`test-data/data 2/` 有模拟数据 CSV |
| `git log --oneline -10` | 团队历史 | 只有一个初始化提交 `a88ed08`，在 `main` 上；没有分支、合并或发布历史可推断团队习惯 |
| CI 和部署配置 | 流水线现状 | 没有 `.github/workflows/` 或其他 CI、部署配置 |
| `inception/practices-discovery/practices-discovery-questions.md` | 访谈结果 | 8 题已全部作答，用户对汇总回复 Looks correct |

`fde-practice/` 是旧练习项目，按用户说明不作为本团队的依据，没有检查。

## 访谈决定

| 题目 | 决定 | 来源 |
|-|-|-|
| Q1 合并方式 | 主干开发；每个单元一个短期分支，检查通过后 squash 合并回 `main`；合并目标是 `main` | 用户选 A（原话：可以） |
| Q2 端到端主线 | 不先做；先定数据模型和接口约定，各单元并行开发，联调时统一验证连通 | 用户选 A |
| Q3 测试顺序 | `test-after`：每写完一层就写并运行这一层的简单测试；验收场景测试保留，对照标准答案 | 用户选 X，自述答案 |
| Q4 覆盖率和合并前检查 | 第一期不设覆盖率下限，以验收场景通过为准；合并前本地跑格式化、检查和测试 | 由 Agent 选择 |
| Q5 测试工具 | 后端 pytest；验收场景用调用后端接口的 pytest 脚本；前端暂不写自动化测试，联调时手工检查 | 由 Agent 选择 |
| Q6 部署和 CI | 第一期只在本地；CI 不启用；上线后合并到 `main` 部署测试环境，生产部署人工审批 | 由 Agent 选择（选项 A） |
| Q7 代码风格 | 前端 Prettier、ESLint、`tsc --noEmit`；后端 Ruff、mypy；金额用精确小数；密码和密钥放环境变量 | 由 Agent 选择（选项 A） |
| Q8 硬性规则 | 没有额外的硬性规则，`discovered-rules.md` 两节都是 `None.` | 由 Agent 选择（选项 A） |

- Q4 到 Q8 由用户交给 Agent 决定：用户表示不需要再多讨论，请 Agent 按建议处理。
- Q4 和 Q5 没有直接采用初稿建议，而是按用户在 Q3 中「测试先简单一点」的要求做了精简：去掉了 80% 行覆盖率下限和 pytest-cov，去掉了前端 Vitest、React Testing Library 和 Playwright。
- Q3 的答案替换了初稿建议的 `custom`（验收测试先写、单元测试后写），改为 `org.md` 默认的 `test-after`。
- 最终的汇总已由用户确认（Looks correct）。

## 尚未解决的不确定点

- 不先做端到端主线、前端不写自动化测试，意味着前后端连通问题要到联调时才会暴露；风险依赖数据模型和接口约定在并行开发前定稳。
- 不设覆盖率下限偏离了 `org.md` 中 `mvp` 的 80% 默认，这是用户授权下的决定；以后若要提高测试要求，需要重新确认。
- `org.md` 中 `mvp` 默认的「合并前由 CI 执行」改为本地执行；上 AWS 前是否启用 CI 仍待以后决定。
- `test-data/data 2/` 目录名带空格，后续脚本引用时要注意路径加引号；数据是否最终放进 `qimu-procurement/` 由后续阶段决定（意图待办 IB-12）。
