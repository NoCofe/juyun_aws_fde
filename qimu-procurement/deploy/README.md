# 栖木采购二期 · 部署

把 Web 系统（后端、前端）部署到一台 EC2，前面用 CloudFront 提供 HTTPS；把 Agent 部署到 AgentCore
Runtime（`STAGING`、`PROD` 两个端点）；开启 CloudWatch Transaction Search。资源和费用见
[资源清单](RESOURCES.md)。

> 当前状态：模板和脚本已写好并通过静态检查（`validate-template`、`bash -n`、`agentcore validate`），
> 还没有在 AWS 上执行。

## 前提

- AWS CLI v2，配置 `juyun`（账号 265389775966），区域 `us-east-1`；脚本默认 `AWS_PROFILE=juyun`，
  发现账号或区域不对就停止。
- 本机工具：`jq`、`openssl`、`git`、`uv`、`npm`、AgentCore CLI（`@aws/agentcore`，已在
  1.0.0-preview.33 上检查）。本机不需要 Docker：Agent 用 CodeZip（ARM64 依赖由 uv 下载）。
- 账号已开通 Nova 2 Lite 和 Nova Pro；CDK 已引导（`CDKToolkit`）。`00-check.sh` 会逐项检查。
- 发布的是**已提交**的代码（`git archive`），先提交 W1–W4 的改动。

## 步骤

所有脚本从仓库根目录运行；每个会改动资源的步骤都先显示变更，输入 `yes` 才执行。

| 顺序 | 命令 | 做什么 |
|-|-|-|
| 0 | `bash qimu-procurement/deploy/scripts/00-check.sh` | 只读检查：身份、区域、Nova 模型、CloudFront 前缀列表、CDK 引导、模板和 `agentcore.json` |
| 1 | `bash qimu-procurement/deploy/scripts/01-web-stack.sh` | 变更集创建 `qimu-web` 堆栈；生成 `/qimu/demo-password`、`/qimu/mcp-signing-key`（SecureString，已存在不动）；记下 CloudFront 域名和 MCP 地址 |
| 2 | `bash qimu-procurement/deploy/scripts/03-agent.sh deploy` | 创建执行角色堆栈 `qimu-agent-role`；`agentcore deploy`；`STAGING` 指向新版本；Runtime ARN 写入 `/qimu/agent/runtime-arn` |
| 3 | `bash qimu-procurement/deploy/scripts/04-observability.sh` | 开启 Transaction Search，Runtime 日志保留 30 天 |
| 4 | `bash qimu-procurement/deploy/scripts/02-app-release.sh` | 打包上传 S3，经 SSM 在实例上安装依赖、迁移、首次导入初始数据、写服务配置、重启服务、健康检查 |
| 5 | 对 `STAGING` 跑评估（`qimu-procurement/evaluation/`，W3），得到结果文件 | |
| 6 | `bash qimu-procurement/deploy/scripts/03-agent.sh release <结果文件>` | 门禁 PASS 并输入 `yes` 后把 `PROD` 切到 `STAGING` 的版本 |
| 7 | `AGENT_QUALIFIER=PROD bash qimu-procurement/deploy/scripts/02-app-release.sh` | 门禁通过后让后端改连 `PROD`，对话页的预发提示随之消失 |

先部署 Agent（第 2 步）再发布应用（第 4 步），应用就直接用 `agentcore` 模式；否则用 `rules` 模式，
Agent 部署后重跑第 4 步即可（也可用 `ASSISTANT_MODE=rules|agentcore` 指定）。

`02-app-release.sh` 的环境变量（都写入 SSM，之后的发布沿用）：

| 变量 | 可选值 | 默认 | SSM 参数 |
|-|-|-|-|
| `ASSISTANT_MODE` | `rules`、`agentcore` | 有 Runtime ARN 时 `agentcore`，否则 `rules` | `/qimu/assistant-mode` |
| `AGENT_QUALIFIER` | `STAGING`、`PROD` | 沿用 SSM 已有值，没有时 `STAGING` | `/qimu/agent/qualifier` |
| `AGENT_PROMPT_VERSION` | `v1` 到 `v5` | `v5` | `/qimu/agent/prompt-version` |

现在后端连 `STAGING`：门禁还没有通过，对话页顶部显示「预发版本，未通过发布门禁：回答仅供试用，以采购单页面为准。」
这个提示在前端构建时写入（`NEXT_PUBLIC_QM_AGENT_CHANNEL`，值为 `STAGING`、`PROD` 或 `rules`），
所以改端点要重新发布应用，不能只改 SSM 后重启。

试用账号 B01、B02、M01、admin 的初始密码只在 SSM 里，交给试用用户时私下取：
`aws ssm get-parameter --name /qimu/demo-password --with-decryption --query Parameter.Value --output text`。

## Agent 的 AgentCore CLI 命令

`03-agent.sh` 在 `qimu-procurement/agent/` 下执行：

```bash
agentcore create --name QimuProcurementAgent --framework Strands --model-provider Bedrock \
  --build CodeZip --language Python --memory none --protocol HTTP --network-mode PUBLIC \
  --skip-git --skip-install --output-dir qimu-procurement/deploy/.build/cli-scaffold   # 只在缺少 CDK 脚手架时，复制 agentcore/cdk
agentcore validate
agentcore deploy --target default --yes          # 代码变化时生成新的不可变版本
agentcore status --json                          # 取 Runtime ARN
```

端点切换用 AWS CLI（与 toolkit 的做法一致，CloudFormation 模板里的端点版本只是创建时的初始值）：

```bash
aws bedrock-agentcore-control list-agent-runtime-versions --agent-runtime-id <id>
aws bedrock-agentcore-control update-agent-runtime-endpoint --agent-runtime-id <id> \
  --endpoint-name STAGING --agent-runtime-version <新版本>    # deploy
aws bedrock-agentcore-control update-agent-runtime-endpoint --agent-runtime-id <id> \
  --endpoint-name PROD --agent-runtime-version <STAGING 版本>  # release，门禁 PASS 后
```

- 预发和正式：新版本只到 `STAGING`；`deploy` 前后核对 `PROD` 版本没有变化。
- 门禁：`release` 调用 `uv run --project qimu-procurement/evaluation python -m qimu_eval.gate <结果文件>`，
  要求退出码 0 且输出以 `PASS` 开头（安全场景 100%、红线 0、验收场景至少 24/25），再要求输入 `yes`。
  门禁命令可用环境变量 `GATE_CMD` 改。发布记录写在 `/qimu/agent/prod-version`、`prod-previous-version`、
  `last-gate`。
- 回退：`bash qimu-procurement/deploy/scripts/03-agent.sh rollback`；查看：`... 03-agent.sh status`。
- 试调用走后端 `POST /api/v1/assistant/chat`：Agent 只接受带后端签发令牌的完整契约请求，
  `agentcore invoke` 只发一句提示词，会得到 400。

## 线上配置怎么写入

`02-app-release.sh` 在实例上生成 `/etc/qimu/backend.env`（root:qimu，0640），值来自 SSM：

| 变量 | 值 |
|-|-|
| `QM_DATABASE_URL` | `sqlite:////var/lib/qimu/qimu.db` |
| `QM_DEMO_PASSWORD`、`QM_MCP_SIGNING_KEY` | SSM SecureString |
| `QM_MCP_ALLOWED_HOSTS` | CloudFront 域名（CloudFront 转发原始 Host） |
| `QM_MCP_ALLOWED_ORIGINS` | `https://<CloudFront 域名>` |
| `QM_ASSISTANT_MODE` | `agentcore`（已部署 Agent）或 `rules` |
| `QM_AGENT_RUNTIME_ARN` | `/qimu/agent/runtime-arn` |
| `QM_AGENT_QUALIFIER` | `/qimu/agent/qualifier`，只接受 `STAGING`、`PROD`，默认 `STAGING`（门禁通过前） |
| `QM_AGENT_REGION` | `us-east-1` |
| `QM_AGENT_TOOL_URL` | `https://<CloudFront 域名>/mcp`（AgentCore 上的 Agent 经公网 HTTPS 调后端工具） |
| `QM_AGENT_PROMPT_VERSION` | `/qimu/agent/prompt-version`，默认 `v5` |
| `QM_AGENT_MODEL_ID` | `us.amazon.nova-2-lite-v1:0` |

前端的 `/etc/qimu/frontend.env` 和构建命令带 `NEXT_PUBLIC_QM_AGENT_CHANNEL`：助手模式为 `agentcore` 时等于
`QM_AGENT_QUALIFIER`，`rules` 时为 `rules`。

首次部署按迁移建库并导入初始数据；之后每次发布先备份数据库（`/var/lib/qimu/qimu.db.bak-<发布编号>`，
保留 5 份），只执行迁移，不重置数据。实例上保留最近 3 个发布目录。
IDE 接入线上 MCP 见 [客户端配置](../skills/procurement-assistant/references/mcp-clients.md)。

## 运维

- 登录实例：`aws ssm start-session --target <InstanceId>`（不开 SSH）。
- 日志：CloudWatch 日志组 `/qimu/web`（后端、前端、发布命令），Runtime 日志
  `/aws/bedrock-agentcore/runtimes/QimuProcurementAgent*`，轨迹在 CloudWatch「GenAI Observability」。
- 重启：在实例上 `systemctl restart qimu-backend qimu-frontend`。
- 回退 Web：`bash qimu-procurement/deploy/scripts/05-web-rollback.sh [发布编号]`。先列出实例上的发布和回退目标
  （默认是 `current` 的上一个），输入 `yes` 后把 `/opt/qimu/app/current` 切过去，重启两个服务并做健康检查。
  加 `RESTORE_DB=yes` 时先停后端，把当前数据库另存为 `qimu.db.before-rollback-<时间>`，再恢复最新的
  `qimu.db.bak-*`（该备份之后写入的数据不在恢复后的库里）。当前发布带了新的数据库迁移时要加
  `RESTORE_DB=yes`，否则旧代码可能读不了新表结构。回退不改 `/etc/qimu/*.env`。
- 回退 Agent：`bash qimu-procurement/deploy/scripts/03-agent.sh rollback`（`PROD` 切回上一版本）。
- 关闭 Agent（应急开关）：`ASSISTANT_MODE=rules bash qimu-procurement/deploy/scripts/02-app-release.sh`。
  后端改用规则答复（`QM_ASSISTANT_MODE=rules`），不再调用 AgentCore，对话页不显示预发提示。
  注意：只把 SSM `/qimu/assistant-mode` 改为 `rules` 再不带变量重跑 `02-app-release.sh` 不起作用，
  脚本在没有 `ASSISTANT_MODE` 时按是否已有 Runtime ARN 重新决定模式，会改回 `agentcore`；
  所以重跑时要带 `ASSISTANT_MODE=rules`。恢复时用 `ASSISTANT_MODE=agentcore` 再发布一次。
- 清理：`bash qimu-procurement/deploy/scripts/99-cleanup.sh`（可加 `REVERT_TRANSACTION_SEARCH=yes`
  把轨迹目的地恢复为 X-Ray）。

## 文件

| 文件 | 内容 |
|-|-|
| `cfn/web-stack.yaml` | VPC、EC2、弹性 IP、安全组、实例角色、发布桶、日志组、CloudFront |
| `cfn/agent-role.yaml` | Agent 执行角色 `qimu-agentcore-runtime` |
| `scripts/lib.sh` | 共用设置和函数（身份检查、变更集、SecureString） |
| `scripts/00-check.sh` … `99-cleanup.sh` | 见上表 |
| `scripts/05-web-rollback.sh` | Web 回退（经 SSM 在实例上切换发布目录，可选恢复数据库备份） |
| `scripts/remote/install-release.sh` | 在实例上执行的安装脚本（经 SSM 调用） |
| `systemd/qimu-backend.service`、`qimu-frontend.service` | 两个服务 |
