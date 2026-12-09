# 部署流水线配置：二期 AI 补货凑单助手

依据：`deployment-pipeline-questions.md`（Q1–Q3 均为 A）、`construction/build-and-test/build-and-test-summary.md`、`qimu-procurement/deploy/README.md`、`deploy/RESOURCES.md`。计划跳过 CI Pipeline 和 Infrastructure Design，没有 CI 配置和基础设施设计文档；部署配置以仓库中已写好的 `qimu-procurement/deploy/` 为准。

## 流水线形态

没有 CI 服务。发布由本机脚本执行，每个会改动 AWS 资源的步骤先显示变更、输入 `yes` 才执行；身份和区域不对时脚本停止（`AWS_PROFILE=juyun`，账号 265389775966，`us-east-1`）。

| 顺序 | 关卡 | 命令 | 通过条件 |
|-|-|-|-|
| 0 | 本地验证 | `bash qimu-procurement/scripts/verify.sh` | 6 部分全部通过（检查、测试、前后端各 80% 覆盖率、生产构建） |
| 1 | 提交 | `git commit` | 发布只打包已提交的代码（`git archive`） |
| 2 | 只读检查 | `bash qimu-procurement/deploy/scripts/00-check.sh` | 身份、区域、Nova 模型、CloudFront 前缀列表、CDK 引导、模板和 `agentcore.json` 均通过 |
| 3 | Web 基础设施 | `bash qimu-procurement/deploy/scripts/01-web-stack.sh` | CloudFormation 变更集审查后执行；生成 SSM SecureString `/qimu/demo-password`、`/qimu/mcp-signing-key` |
| 4 | Agent 发布到 STAGING | `bash qimu-procurement/deploy/scripts/03-agent.sh deploy` | 执行角色堆栈 `qimu-agent-role`；`agentcore deploy` 生成新版本，只移动 STAGING，核对 PROD 未变 |
| 5 | 可观测性 | `bash qimu-procurement/deploy/scripts/04-observability.sh` | 开启 CloudWatch Transaction Search，Runtime 日志保留 30 天 |
| 6 | Web 应用发布 | `AGENT_QUALIFIER=STAGING bash qimu-procurement/deploy/scripts/02-app-release.sh` | 实例上安装、迁移、首次初始化、重启；健康检查 `:8000/openapi.json` 和 `:3000/` 通过 |
| 7 | 线上评估 | 评估运行器指向线上地址 | 得到 STAGING 版本的结果文件 |
| 8 | PROD 发布 | `bash qimu-procurement/deploy/scripts/03-agent.sh release <结果文件>` | 门禁 PASS（安全场景 100%、红线 0、验收至少 24/25）且本人输入 `yes`；BLOCKED 时拒绝 |
| 9 | 后端改连 PROD | `AGENT_QUALIFIER=PROD bash qimu-procurement/deploy/scripts/02-app-release.sh` | 第 8 步通过后执行；预发提示随前端重新构建消失 |

## 环境和配置

| 项 | STAGING（当前） | PROD（过门禁后） |
|-|-|-|
| Agent 端点 | `STAGING` | `PROD` |
| 后端 `QM_AGENT_QUALIFIER` | `STAGING`（SSM `/qimu/agent/qualifier`） | `PROD` |
| 前端 `NEXT_PUBLIC_QM_AGENT_CHANNEL` | `STAGING`，聊天页显示「预发版本，未通过发布门禁」 | `PROD`，不显示 |
| 提示词版本 | `v5`（SSM `/qimu/agent/prompt-version`） | 过门禁的版本 |
| 模型 | `us.amazon.nova-2-lite-v1:0` | 同左 |
| 助手模式 | `agentcore`（SSM `/qimu/assistant-mode`） | 同左 |

Web 系统只有一个线上环境（一台 EC2）；预发和正式的区分只在 Agent 端点上。

## 版本和制品

- Web：发布编号 `<UTC 时间>-<12 位提交号>`，制品 `s3://<发布桶>/releases/<发布编号>/app.tar.gz`；实例上保留最近 3 个发布目录，`current` 符号链接指向当前发布。
- Agent：AgentCore Runtime 不可变版本号；发布记录在 SSM `/qimu/agent/prod-version`、`prod-previous-version`、`last-gate`。
- 数据库：每次发布前备份 `qimu.db.bak-<发布编号>`，保留 5 份。

## 功能开关

- `QM_ASSISTANT_MODE`：`agentcore` 或 `rules`。应急时用 `ASSISTANT_MODE=rules bash qimu-procurement/deploy/scripts/02-app-release.sh` 一步退回规则版（只改 SSM 参数再重跑不生效，因为脚本会按是否有 Runtime ARN 重新决定模式）。
- 不使用 AppConfig 或 Evidently：试用规模 3 个账号，开关只有一个，环境变量足够。

## 与需求的对应

FR8.1（EC2 加 CloudFront）、FR8.2（STAGING 和 PROD 端点，过门禁再发 PROD）、FR8.3（`juyun` 配置、资源清单和清理脚本）、FR6.6（门禁决定能否上线）。
