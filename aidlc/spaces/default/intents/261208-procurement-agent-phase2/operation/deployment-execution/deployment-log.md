# 部署记录：二期 AI 补货凑单助手

时间：2026-12-09 09:59–10:35（+08:00）。执行人：本机脚本，`AWS_PROFILE=juyun`（账号 `********5966`，IAM 用户 `jiangzhixuan`），区域 `us-east-1`。
依据：`deployment-execution-questions.md`（Q1=A，补充先合并到 `main` 再上线；Q2=B，一次授权，脚本以 `CONFIRM=yes` 执行）、`deployment-pipeline/cd-config.md`、`deployment-strategy.md`。

## 发布的代码

| 步骤 | 结果 |
|-|-|
| 提交二期代码和 AI-DLC 记录 | `d430620`，分支 `phase2-procurement-assistant`，已推送 |
| 合并到 `main` | 合并提交 `ff383b4`，已推送 |
| 部署中修复的脚本问题 | 分支 `fix/deploy-first-release` 提交 `75cc503`，快进合并到 `main` 并推送 |
| 线上发布编号 | `20261209T023201Z-75cc503e18d2`（`main` 的 `75cc503`） |

根目录的 `node_modules/` 不属于项目，没有提交。

## 执行顺序

| 时间 | 命令 | 结果 |
|-|-|-|
| 09:59 | `00-check.sh` | 通过：Nova 2 Lite 和 Nova Pro 可用，CDK 已引导，三个堆栈都不存在，模板和 `agentcore.json` 校验通过 |
| 10:00–10:07 | `01-web-stack.sh` | 堆栈 `qimu-web` CREATE_COMPLETE（17 个资源：VPC、EC2、EIP、CloudFront、S3 发布桶、日志组等）；生成 SSM SecureString `/qimu/demo-password`、`/qimu/mcp-signing-key` |
| 10:07–10:20 | `03-agent.sh deploy` 第 1 次 | 执行角色堆栈 `qimu-agent-role` 创建完成；`agentcore deploy` 成功（堆栈 `AgentCore-QimuProcurementAgent-default`，Runtime 版本 1）；脚本在读取 Runtime ARN 时失败，退出码 1 |
| 10:21 | 修复 `03-agent.sh` 后重跑 `status` | STAGING、PROD 均为版本 1，READY |
| 10:21–10:26 | `03-agent.sh deploy` 第 2 次 | 角色堆栈无变更；CLI 无代码变化；STAGING → 版本 1；Runtime ARN 写入 SSM `/qimu/agent/runtime-arn` |
| 10:26 | `04-observability.sh` | 轨迹目的地切到 CloudWatch Logs（Transaction Search）；1% span 建索引；日志保留 30 天 |
| 10:28 | `02-app-release.sh` 第 1 次 | 脚本第 56 行报错退出（变量后紧跟中文标点），没有改动实例 |
| 10:29–10:30 | `02-app-release.sh` 第 2 次 | 实例上依赖安装完成，首次导入数据时找不到模拟数据目录，发布失败，`current` 未建立，服务未启动 |
| 10:31–10:33 | `02-app-release.sh` 第 3 次 | 成功：迁移到最新、首次导入数据、前后端构建、切换 `current`、重启服务，健康检查第 2 次通过 |
| 10:35 | `smoke.sh`（新增） | 10 项全部通过，见 `smoke-test-results.md` |

## 部署中发现并修复的问题

| 问题 | 原因 | 修复 |
|-|-|-|
| `03-agent.sh` 部署后读不到 Runtime ARN | AgentCore CLI 1.0.0-preview.33 的 `status --json` 用 `identifier` 字段，不是 `arn`；JSON 后还追加「Update available」提示 | 改为读取 `deployedState…runtimeArn`，并只解析 JSON 部分 |
| `04-observability.sh` 把账号里其他 Runtime 的日志组也设为保留 30 天 | 按前缀 `/aws/bedrock-agentcore/runtimes/` 匹配了全部日志组 | 脚本改为只匹配本项目 Runtime；已改动的 3 个外部日志组按 CloudTrail 核对：`qimu_procurement_agent`、`qimu_procurement_mcp` 原本就是 30 天（同事 2026-12-09 09:31 设置），值未变；`openclawEnterprise-gBrpRN7CAQ-DEFAULT` 原本没有设置保留期，已用 `delete-retention-policy` 恢复为永久保留 |
| `02-app-release.sh`、`05-web-rollback.sh` 报 `unbound variable` | `$变量` 后紧跟全角标点，bash 把标点字节当成变量名的一部分 | 所有这类位置改为 `${变量}` |
| 首次部署导入数据找不到目录 | systemd 中 `EnvironmentFile` 的值覆盖 `--setenv`，`QM_SEED_DIR` 指向还不存在的 `current` | 用排在后面的第二个 `EnvironmentFile` 指定本次发布目录；首次部署改以 `.seeded` 标记判断，避免中途失败后不再导入数据 |

## 线上状态

| 项 | 值 |
|-|-|
| 网站 | https://d34eet9di14ygu.cloudfront.net |
| MCP 地址 | https://d34eet9di14ygu.cloudfront.net/mcp |
| 助手模式 | `agentcore`，后端连 Agent 端点 `STAGING`，提示词 v5，模型 `us.amazon.nova-2-lite-v1:0` |
| 聊天页 | 显示「预发版本，未通过发布门禁」 |
| Agent Runtime | `QimuProcurementAgent_QimuProcurementAgent-hkm2ak5169`，版本 1 |
| STAGING 端点 | 版本 1，READY |
| PROD 端点 | 版本 1，READY（见下方说明） |
| 演示密码 | 线上与本地不同，存于 SSM `/qimu/demo-password`，取值：`aws ssm get-parameter --name /qimu/demo-password --with-decryption --query Parameter.Value --output text --profile juyun --region us-east-1` |

**PROD 端点说明**：AgentCore CLI 首次部署时同时创建 STAGING 和 PROD 两个端点，都指向唯一的版本 1，所以 PROD 现在也是未过门禁的 v5 代码。线上后端不调用 PROD；`03-agent.sh release` 只在门禁 PASS 后才移动 PROD。v6 过门禁后按 `cd-config.md` 第 8、9 步发布。

## 未改动的资源

账号中已有的 Runtime `qimu_procurement_agent`、`qimu_procurement_mcp`、`openclawEnterprise` 没有被修改（日志保留期已核对和恢复，见上表）。

## 回退

按 `deployment-pipeline/rollback-runbook.md`。本次 Web 只有一个发布，`05-web-rollback.sh` 暂无可回退的上一个发布；助手应急退回规则版用 `ASSISTANT_MODE=rules bash qimu-procurement/deploy/scripts/02-app-release.sh`。
