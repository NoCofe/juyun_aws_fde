# 栖木采购二期 · AWS 资源清单与费用估算

账号 265389775966（CLI 配置 `juyun`），区域 `us-east-1`。所有资源带标签 `project=qimu-procurement`，
用 `deploy/scripts/99-cleanup.sh` 按依赖逆序删除。本文件只是清单和估算；部署脚本已写好但还没有执行。

## 资源清单

| # | 资源 | 用途 | 规格 | 创建方式 |
|-|-|-|-|-|
| 1 | EC2 实例 `qimu-web` | 运行后端 FastAPI（8000）和前端 Next.js（3000），systemd 服务 `qimu-backend`、`qimu-frontend` | t4g.small（2 vCPU、2 GB，ARM），Amazon Linux 2023，按需 | `cfn/web-stack.yaml` |
| 2 | EBS 根卷 | 系统、代码、SQLite 数据库 `/var/lib/qimu/qimu.db`、2 GB 交换文件 | 20 GB gp3，加密 | 同上 |
| 3 | 弹性 IP | CloudFront 源站的固定地址 | 1 个公网 IPv4 | 同上 |
| 4 | VPC、公有子网、互联网网关、路由表 | 实例网络；不用 NAT 网关 | 10.42.0.0/16 | 同上 |
| 5 | 两个安全组 | 3000、8000 端口只允许 CloudFront 源站地址（托管前缀列表 `pl-3b927c52`）；不开 SSH | — | 同上 |
| 6 | IAM 实例角色 | SSM 会话和命令、CloudWatch Agent、只调用 `QimuProcurementAgent_*` Runtime、只读 `/qimu/*` 参数、只读发布桶 `releases/*` | — | 同上 |
| 7 | CloudFront 分发 | 默认域名 HTTPS；`/` 到前端，`/api/*` 和 `/mcp` 到后端（不缓存），`/_next/static/*` 缓存 | PriceClass_100，HTTP/2 和 HTTP/3 | 同上 |
| 8 | S3 发布桶 | 发布包和远程安装脚本；30 天后自动删除 | SSE-S3 加密，禁止公开访问，只允许 HTTPS | 同上 |
| 9 | CloudWatch 日志组 `/qimu/web` | 后端、前端日志和发布命令输出 | 保留 30 天 | 同上 |
| 10 | SSM 参数 `/qimu/demo-password`、`/qimu/mcp-signing-key` | 试用账号初始密码、MCP 令牌签名密钥 | SecureString（aws/ssm 托管密钥），随机生成 | `scripts/01-web-stack.sh` |
| 11 | SSM 参数 `/qimu/web/domain`、`/qimu/agent/*`、`/qimu/assistant-mode` | CloudFront 域名、MCP 地址、Runtime ARN、端点版本记录、助手模式 | String，标准层 | `scripts/01-web-stack.sh`、`03-agent.sh`、`02-app-release.sh` |
| 12 | IAM 角色 `qimu-agentcore-runtime` | Agent 执行角色：只调用 Nova 2 Lite 和 Nova Pro，写 Runtime 日志、轨迹和指标，拉取镜像 | — | `cfn/agent-role.yaml` |
| 13 | AgentCore Runtime `QimuProcurementAgent` | Strands Agent（Nova 2 Lite），公网模式，CodeZip ARM64，开启观测；空闲会话 300 秒回收 | 按用量计费 | `agentcore deploy`（`scripts/03-agent.sh`） |
| 14 | Runtime 端点 `STAGING`、`PROD` | 预发（待评估版本）和正式（门禁通过的版本） | — | 同上 |
| 15 | CloudFormation 堆栈 `AgentCore-QimuProcurementAgent-default` | AgentCore CLI 用 CDK 生成，包含 13、14 和代码包 | — | 同上 |
| 16 | CloudWatch 日志组 `/aws/bedrock-agentcore/runtimes/QimuProcurementAgent*` | Runtime 日志 | 保留 30 天 | Runtime 自动创建，`04-observability.sh` 设保留期 |
| 17 | CloudWatch Transaction Search | X-Ray span 写入 `aws/spans`，GenAI Observability 面板按 Session / Trace 查询；1% 索引 | 账号级设置 | `scripts/04-observability.sh` |
| 18 | Amazon Bedrock 调用 | Nova 2 Lite（`us.amazon.nova-2-lite-v1:0`）主模型和 LLM 评审；Nova Pro 只在模型对比评估中使用 | 跨区域推理配置 us. | 按调用计费 |
| 19 | AgentCore Evaluations | 部署后对 STAGING 会话跑内置 GoalSuccessRate 和自定义评估器（不开在线评估） | 按用量计费 | `evaluation/qimu_eval/agentcore_eval.py`（W3） |

已存在、不由本项目创建的：CDK 引导堆栈 `CDKToolkit`（账号内共用，清理时保留）。

## 月费估算（试用期，按 28 名采购员规模）

**用量假设**：28 名采购员 × 每天 20 次问答 × 每月 22 个工作日 = **12,320 次问答/月**；每次问答平均
2 次模型调用，合计约 9,000 个输入 token、500 个输出 token（系统提示词约 1,500、工具说明约 1,200、
工具返回和历史约 6,000）；每名采购员每天约 3 个对话会话，共 1,848 个会话/月。token 数是估计值，
W3 首轮评估测出实际平均值后按同样公式更新。

**单价**：2026-12-08 用 AWS Price List API（`aws pricing get-products`，us-east-1）查询的按需价格。

| 资源 | 计算 | 月费（美元） |
|-|-|-|
| Bedrock Nova 2 Lite 输入 | 12,320 × 9,000 = 110.9M token × 0.33 / 1M | 36.59 |
| Bedrock Nova 2 Lite 输出 | 12,320 × 500 = 6.16M token × 2.75 / 1M | 16.94 |
| AgentCore Runtime 内存 | 1,848 会话 × 10 分钟（对话 5 分钟 + 空闲回收 5 分钟）= 308 小时 × 2 GB × 0.00945 | 5.82 |
| AgentCore Runtime CPU | 12,320 次 × 2 秒实际计算（等模型返回时不计 CPU）= 6.8 vCPU 小时 × 0.0895 | 0.61 |
| EC2 t4g.small | 730 小时 × 0.0168 | 12.26 |
| EBS gp3 20 GB | 20 × 0.08 | 1.60 |
| 公网 IPv4（弹性 IP） | 730 小时 × 0.005 | 3.65 |
| CloudFront | 预计每月 < 5 GB、< 50 万次请求，在每月 1 TB 和 1,000 万次请求的永久免费额度内；源站到 CloudFront 的流量不收费 | 0.00 |
| CloudWatch Logs 和 Transaction Search | 应用、Runtime 日志约 1 GB + span 约 0.25 GB，按 0.50 / GB 写入；1% 索引在免费额度内；保留 30 天 | 1.00 |
| S3 发布桶 | < 1 GB，30 天自动删除 | 0.02 |
| SSM 参数 | 标准层和 aws/ssm 托管密钥不收费 | 0.00 |
| AgentCore Evaluations（线上） | 不开在线评估 | 0.00 |
| CloudWatch Synthetics 巡检 `qimu-p2-site`（2026-12-09 加） | 每 15 分钟 1 次 = 2,880 次 × 0.0012；不调用助手 | 3.46 |
| CloudWatch 告警（2026-12-09 加） | 5 个单指标告警 × 0.10 + 1 个 4 指标的计算告警 × 0.40 | 0.90 |
| CloudWatch 仪表盘 `qimu-p2-procurement` | 账号内第 2 个自定义仪表盘，在 3 个的免费额度内 | 0.00 |
| **合计** | | **82.85** |

监控三项按 CloudWatch 公开价目计算，未用 Price List API 复核。

结论：试用期月费约 **83 美元**，低于 100 美元的目标（NFR7、约束 C-R03）。Bedrock 占约 68%，对 token
数最敏感：平均输入涨到每次 15,000 个 token 时合计约 103 美元。超出时的手段：系统提示词和工具说明
开启提示词缓存（缓存读取 0.075 / 1M token）、历史从 10 轮减到 6 轮、确认没有重复调用工具。

不计入：开发期本机调用 Bedrock 的费用、账号已有的 CDK 引导资源、税费。EC2 按需价格；如果试用期
只在工作时间使用，可以停机（停机期间只收 EBS 和弹性 IP 费用）。

## 评估运行费用（单独计，FR6.5、NFR7）

按 W3 数据集约 55 条、平均 1.5 轮计，每次全量评估约 83 次问答，每次问答 token 同上。

| 项目 | 计算 | 每次（美元） |
|-|-|-|
| 被测 Agent，Nova 2 Lite | 0.75M 输入 × 0.33 + 0.04M 输出 × 2.75 | 0.36 |
| 被测 Agent，Nova Pro（模型对比） | 0.75M 输入 × 0.80 + 0.04M 输出 × 3.20 | 0.73 |
| LLM 评审「有依据」，Nova 2 Lite | 83 × 4,000 输入 + 300 输出 | 0.18 |
| AgentCore Evaluations 内置 GoalSuccessRate | 55 会话 × 6,000 输入 × 2.40 / 1M + 55 × 300 输出 × 12.00 / 1M | 0.99 |
| AgentCore Evaluations 自定义评估器 | 55 会话 × 2 个 × 0.0015 | 0.17 |

一轮完整迭代（v1、v2、v3 用 Nova 2 Lite 各一次，v3 用 Nova Pro 一次，每次都跑 LLM 评审，AgentCore
Evaluations 对上线版跑一次）约 0.36 × 3 + 0.73 + 0.18 × 4 + 0.99 + 0.17 = **3.69 美元**；按准备展示
期间跑 5 轮估算约 **18 美元**，一次性，不计入月费。

## 已知风险

- CloudFront 到 EC2 源站这一段是 HTTP（EC2 上没有证书），经过公网，安全组只允许 CloudFront 地址。
  浏览器到 CloudFront 是 HTTPS。如需源站加密，可改用 CloudFront VPC 源（实例放私有子网，需要 NAT
  网关，约每月 33 美元，会超出预算）或在实例上配置受信证书。
- SQLite 和代码在同一块 EBS 上，实例故障时数据会丢；试用期可接受，发布脚本每次升级前在
  `/var/lib/qimu/` 留最近 5 个数据库备份。
