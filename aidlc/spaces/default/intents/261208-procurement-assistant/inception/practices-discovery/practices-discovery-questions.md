# 开发实践 - 访谈问题

> 这是全新项目，团队还没有既有实践。每题的选项 A 是按框架默认值和前面阶段已确认的事实给出的建议，详见 `team-practices.md` 初稿和 `evidence.md`。

## Q1. [发布工程师] 代码怎么合并？

背景：整个 `juyun` 是一个 git 仓库，主干是 `main`。开发阶段多个 Agent 会同时开发不同的工作单元。

A. 主干开发：每个工作单元在自己的短期分支上开发，完成并通过检查后 squash 合并回 `main`，一个单元一个提交；合并目标就是 `main`
B. 所有人直接在 `main` 上提交，不建分支
X. Other (please specify)

[Answer]: A. 主干开发：每个工作单元在自己的短期分支上开发，完成并通过检查后 squash 合并回 `main`，一个单元一个提交；合并目标就是 `main`
**Mode:** chat（用户原话：可以）

## Q2. [项目负责人] 先做一条很薄的端到端主线吗？「端到端主线」（walking skeleton）是一个最小版本，从页面、后端到数据库完整跑通一次，先证明各部分能连起来，再开发正式功能。

背景：`mvp` 方案默认先做。但这样第一个单元要先走完所有开发阶段并由你确认，其他单元才开始并行，会推迟并行开发的开始时间，和「今天完成第一期」有冲突。

A. 不先做。先定好数据模型和接口约定，各单元直接并行开发，联调阶段再统一验证连通
B. 先做。第一个单元打通端到端主线并经你确认后，其他单元再并行开发
X. Other (please specify)

[Answer]: A. 不先做。先定好数据模型和接口约定，各单元直接并行开发，联调时再统一验证
**Mode:** chat

## Q3. [质量工程师] 测试和代码谁先写？

背景：结果必须和标准答案完全一致，验收以场景为准。

A. 混合顺序（custom）：先按验收场景写好可重复执行的验收测试和标准答案比对，再写各层代码；各层的单元测试在该层写完后补上
B. 测试驱动（tdd）：每段代码都先写单元测试再实现
C. 验收测试驱动（atdd）：只要求验收测试先写，其余不限
D. 先写代码再写测试（test-after）
X. Other (please specify)

[Answer]: X. 今天做的 Web 系统，边做边写测试用例，测试先简单一点（按 test-after：每写完一层就写这一层的简单测试；验收场景测试照常保留，用来对照标准答案）。
**Mode:** chat

## Q4. [质量工程师] 覆盖率和合并前检查怎么定？

背景：`mvp` 方案默认要求 80% 行覆盖率，并在合并前由 CI 执行；目前没有 CI，第一期只在本地。

A. 后端行覆盖率不低于 80%，前端不设下限；合并前在本地跑格式化、检查、类型检查和测试，全部通过才合并
B. 不设覆盖率下限，只要求验收场景通过
C. 前端和后端都要求不低于 80%
X. Other (please specify)

[Answer]: X. 用户表示不需要再多讨论，交由 Agent 按建议处理；结合 Q3「测试先简单一点」，第一期不设覆盖率下限，以第一期验收场景通过为准；合并前在本地跑格式化、检查和测试，通过才合并。
**Mode:** chat（由 Agent 按用户授权选择）

## Q5. [质量工程师] 用什么测试工具？

背景：后端 Python 3.12，前端 Next.js。

A. 后端 pytest 加 pytest-cov；前端 Vitest 加 React Testing Library；验收场景用直接调用后端接口的 pytest 脚本，另用 Playwright 抽查几个关键页面
B. 验收场景全部用 Playwright 在浏览器里跑
X. Other (please specify)

[Answer]: X. 交由 Agent 按建议处理，并按「测试先简单一点」精简：后端 pytest；验收场景用直接调用后端接口的 pytest 脚本；前端暂不写自动化测试，靠联调时手工检查关键页面。
**Mode:** chat（由 Agent 按用户授权选择）

## Q6. [发布工程师] 部署和 CI 怎么安排？

背景：第一期以本地跑通验收为完成标准，AWS 部署等你补充信息后再做。

A. 第一期只在本地运行；CI 流水线第一期先不启用，开发阶段的 CI 步骤只产出配置备用；上线后按框架默认：合并到 `main` 后部署测试环境，生产部署要人工审批
B. 第一期就启用 GitHub Actions，在推送时跑检查和测试
X. Other (please specify)

[Answer]: A. 第一期只在本地运行；CI 先不启用（持续集成阶段已从计划中跳过）；上线后按框架默认：合并到 `main` 后部署测试环境，生产部署要人工审批
**Mode:** chat（由 Agent 按用户授权选择）

## Q7. [开发工程师] 代码风格用哪些工具和约定？

背景：项目还没有任何格式化和检查配置。

A. 前端：Prettier、ESLint（Next.js 规则）、`tsc --noEmit`；后端：Ruff（格式化和检查）、mypy，配置放 `pyproject.toml`；金额一律用精确小数，不用浮点数；密码和密钥放环境变量，不写进代码和日志
B. 只做格式化，不做类型检查
X. Other (please specify)

[Answer]: A. 前端：Prettier、ESLint（Next.js 规则）、`tsc --noEmit`；后端：Ruff（格式化和检查）、mypy，配置放 `pyproject.toml`；金额一律用精确小数，不用浮点数；密码和密钥放环境变量，不写进代码和日志
**Mode:** chat（由 Agent 按用户授权选择）

## Q8. [项目负责人] 有没有必须遵守（ALWAYS）或绝对禁止（NEVER）的硬性规则要写进项目规则？

背景：写进项目规则后，后面所有阶段的 Agent 都会遵守。

A. 没有额外的硬性规则
B. 有（请说明）
X. Other (please specify)

[Answer]: A. 没有额外的硬性规则
**Mode:** chat（由 Agent 按用户授权选择）

## Consolidated Summary Confirmation

- 合并：主干开发，每个工作单元一个短期分支，检查通过后 squash 合并回 `main`
- 端到端主线：不先做；先定数据模型和接口约定，各单元直接并行开发，联调时统一验证
- 测试顺序：边做边写，每写完一层就写这一层的简单测试；验收场景测试保留，用来对照标准答案
- 覆盖率：第一期不设下限，以第一期验收场景通过为准；合并前本地跑格式化、检查和测试
- 测试工具：后端 pytest；验收场景用调用后端接口的 pytest 脚本；前端暂不写自动化测试，联调时手工检查
- 部署和 CI：第一期只在本地；CI 不启用；上线后合并到 `main` 部署测试环境，生产部署人工审批
- 代码风格：前端 Prettier、ESLint、`tsc --noEmit`；后端 Ruff、mypy；金额用精确小数；密码和密钥放环境变量
- 硬性规则：没有额外的

Does this all look correct before I generate the artifact?

- Looks correct
- Request changes

[Answer]: Looks correct
