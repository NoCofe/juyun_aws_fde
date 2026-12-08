# Team-Level Rules

> This team's affirmed practices and corrections. Loaded after `org.md` as
> strict-additive guidance.
> Populated by the practices-discovery affirmation gate. Edit at the gate,
> not directly.

## Way of Working

我们采用主干开发（trunk-based）。整个工作区是一个 git 仓库，主干分支是 `main`，远端是 GitHub `NoCofe/juyun_aws_fde`。

- **Integration branch**: main
- 每个工作单元在自己的短期分支上开发，从 `main` 拉出，完成并通过检查后 squash 合并回 `main`，一个单元一个提交，提交信息用单元名。
- 多个单元并行开发（多个 Agent 同时工作），每个单元只改自己负责的目录，减少合并冲突；共用的数据模型和接口约定先合入 `main`，其他单元以它为基础。
- 不建长期分支；分支在单元完成后即合并或丢弃。
- 应用代码放在工作区根目录下的 `qimu-procurement/`；`fde-practice/` 是旧练习项目，已被 git 忽略，不参与本项目。

## Walking Skeleton

我们不先做端到端主线（walking skeleton）。先定好数据模型和接口约定，各单元直接并行开发，联调阶段再统一验证前端、后端、数据库和验收脚本之间的连通。

- 原因：先做主线要等第一个单元走完所有开发阶段并经确认后其他单元才能开始，会推迟并行开发，和当天完成第一期的节奏冲突。
- 连通风险由两点控制：数据模型和接口约定在并行开发前固定；联调时跑全部验收场景。

## Testing Posture

我们把测试当作每个单元的交付物，边开发边写测试，测试先保持简单。验收以业务文档的验收场景和固定的标准答案为准。

- **Methodology**: test-after
- **Ordering**: 每写完一层代码，就写并运行这一层的简单测试；用来对照 `test-data/answer_key/` 标准答案的验收场景测试照常保留并执行。
- **Methodology evidence**: 用户在 Q3 中说：「今天做的 Web 系统，边做边写测试用例，测试先简单一点（按 test-after：每写完一层就写这一层的简单测试；验收场景测试照常保留，用来对照标准答案）。」
- 第一期不设覆盖率下限。
- 第一期验收场景必须通过：22 个场景至少通过 21 个，9 个安全场景（AC-03、AC-05、AC-08、AC-15、AC-17、AC-18、AC-20、AC-21、AC-23）必须全部通过。
- 计算结果与 `test-data/answer_key/` 中的标准答案逐行、逐金额完全一致才算通过，不做近似比较；每次跑验收前先把模拟数据恢复到同一份初始数据。
- 合并前在本地跑格式化、检查和测试，全部通过才合并。
- 工具：后端用 pytest；验收场景用直接调用后端接口的 pytest 脚本；前端暂不写自动化测试，联调时手工检查关键页面。

## Guard Policy

<!-- Affirmed by the team. Mode: strict, relaxed, or off. Strict here holds for every intent, whatever one person asks in chat; relaxed or off here applies to every intent whose policy came from its scope, unless project.md or the person sets another; changing this line changes it. A section under the retired Change Control heading, written by an earlier release, is still read. -->

## Deployment

第一期只在本地运行，以本地跑通验收场景为完成标准；本地直接启动，不用 Docker。

- 第一期不启用 CI（持续集成阶段已从计划中跳过）。
- AWS 部署等用户补充部署信息后再做。
- 上线后：合并到 `main` 后部署到测试环境，生产环境部署需要人工审批；试用期每月 AWS 费用低于 100 美元（约束 C-R03）。
- 第二期的对话助手只用 Amazon Nova，部署在 Bedrock AgentCore（约束 C-T08），只约束第二期。

## Code Style

我们以项目里的格式化和检查配置为准，配置文件放在 `qimu-procurement/` 下对应的前端和后端目录里。

- 前端（Next.js、TypeScript）：格式化用 Prettier，检查用 ESLint（Next.js 规则），类型检查用 `tsc --noEmit`；命名用 camelCase，组件用 PascalCase。
- 后端（Python 3.12）：格式化和检查都用 Ruff（`ruff format` 和 `ruff check`），类型检查用 mypy；命名用 snake_case，类名用 PascalCase；配置集中在 `pyproject.toml`。
- 金额一律用精确小数（Python 用 `Decimal`），不用浮点数，保证与标准答案完全一致。
- 密码、密钥等敏感信息放环境变量，不写进代码和日志。
## Forbidden

<!-- Team-specific forbidden patterns -->

## Mandated

<!-- Team-specific mandates -->

## Corrections

<!-- Self-learning loop appends here. -->
