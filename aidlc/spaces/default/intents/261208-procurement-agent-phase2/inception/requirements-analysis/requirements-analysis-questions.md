# 需求分析问题：二期 AI 采购助手（Agent-DLC）

背景已经清楚的部分不再提问：二期必须是真正的 AI Agent；助手用 Amazon Nova，部署在 Bedrock AgentCore（约束 C-T08，区域 us-east-1）；Quick 接入可以先放下，改用 IDE 通过 Skill + MCP 接入；走轻量 AI-DLC 流程；明天下午展示，要覆盖评分的五个维度（任务完成度、优化迭代、技术深度、流程完整性、现场展示），其中需求说明、评估结果、上线可观测性三块必须展示。验收沿用业务文档第 8 节的 25 个场景（11 个安全场景必须全过，至少过 24 个）。

下面的问题决定 Agent 怎么搭、怎么评估、怎么部署。每题在 `[Answer]:` 后填字母，或写自己的话。

## Q1：Agent 的架构

现在的助手是正则路由，Nova 只做意图分类。要换成真正的 Agent，Agent 放在哪里、怎么调用业务数据？

A. Agent 运行在 AgentCore Runtime 上（用 Strands Agents 框架，模型 Nova），通过带登录人身份的短期令牌调用我们后端的工具（查补货、查方案、查采购单、查待审批、查制度、查知识、生成草稿）；确认、提交、审批不做成工具，只能在网页本人操作。Web 聊天窗口和 IDE 都用同一套工具（推荐）
B. Agent 逻辑写在我们的 FastAPI 后端里，直接调用 Bedrock Converse API（Nova 的工具调用）；AgentCore 只用来托管一个薄的入口
C. Agent 运行在 AgentCore Runtime 上，工具通过 AgentCore Gateway 把我们的 REST/MCP 接口转成 MCP 工具
X. Other (please specify)

[Answer]: A. 并参考教练提供的 Agent 构建路径：workshop 代码 https://github.com/aws-samples/sample-eval-first-building-enterprise-agents-with-agentcore 和 Agentcore Starter toolkit https://github.com/heqiqi/Agent-dlc-agentcore-toolkit

## Q2：用哪个 Nova 模型

工具调用和中文理解能力越强，评估分数越高，但费用也越高。教练的 workshop 用 Nova 2 Lite（`us.amazon.nova-2-lite-v1:0`）做 Agent 和评审模型，并提供换模型对比的实验；它提醒 Nova Micro 在工具调用下不稳定。培训账号不能用 Anthropic 模型，所以 toolkit 里默认的 Claude Haiku 要换成 Nova。

A. 主模型用 Nova 2 Lite，评估时换成 Nova Pro 再跑一遍，对比成绩、延迟和成本，作为「优化迭代」的一组数据；评审模型用 Nova 2 Lite（推荐）
B. 主模型用 Nova Pro，对比 Nova 2 Lite
C. 只用 Nova 2 Lite，不做模型对比
D. 先查培训账号里实际开通了哪些 Nova 模型，再定
X. Other (please specify)

[Answer]: A

## Q3：评估方法和迭代数据

评分要求展示从初始版本到上线版本的迭代过程和每个阶段的量化数据。两个参考仓库都用 AgentCore Evaluations：内置评估器（如 GoalSuccessRate）加自定义评估器（代码检查和 LLM 评审），按 Session、Trace 两个粒度打分，并用门禁决定能否发布。

A. 评估集 = 业务文档 25 个验收场景 + 知识问答题 + 越权和注入类攻击题（约 50 到 60 条），作为 AgentCore Evaluations 的数据集；评估器 = 内置 GoalSuccessRate + 自定义代码评估器（数字与标准答案一致、红线：不得提交、确认、越权泄露）+ LLM 评审（回答是否有依据）；另记录工具选择正确率、延迟、token 和费用。按版本记录：v0 现有规则版（基线）、v1 最简单的 Agent、v2 改提示词和护栏、v3 上线版，每版都用同一数据集打分，用门禁决定能否上线（推荐）
B. 只在本地用脚本跑 25 个验收场景，指标只看通过率和安全通过率，不用 AgentCore Evaluations
C. 在 A 的基础上，再加 Online 评估（线上流量抽样打分）和 bad case 回流到数据集
X. Other (please specify)

[Answer]: A

## Q4：可观测性

评分要求上线后能看到单个 Session 的结果、单次工具调用的结果、长程任务的完整轨迹。

A. 两层都做：AgentCore Observability（OpenTelemetry 轨迹经 CloudWatch Transaction Search 进入 GenAI 观测面板，AgentCore Evaluations 也从这里读取），加上我们自己保存每个会话、每次模型调用和工具调用（输入摘要、输出摘要、耗时、token、是否出错），在 Web 里给管理员一个「助手运行记录」页面查看完整轨迹（推荐）
B. 只用 AgentCore Observability 和 CloudWatch
C. 只在我们自己的数据库里记录，在 Web 里查看
X. Other (please specify)

[Answer]: A

## Q5：Web 系统和后端部署在哪里

一期网站、后端和数据库也要部署上去，3 个试用账号要能直接用。试用期整体月费用目标低于 100 美元。

A. 一台 EC2（t4g.small，Amazon Linux），后端和前端用 systemd 直接运行，SQLite 放在 EBS 上，前面用 CloudFront 提供 HTTPS；AgentCore Runtime 单独部署；月费估算约 25 到 40 美元（推荐）
B. App Runner 跑后端和前端，RDS MySQL（db.t4g.micro）存数据；月费估算约 50 到 80 美元
C. Lightsail 一台实例跑全部服务，SQLite；月费估算约 10 到 20 美元，但和 AWS 其他服务的集成展示较少
X. Other (please specify)

[Answer]: A

## Q6：AWS 账号和权限

部署需要能访问培训账号。

A. 本机已经配好培训账号的 AWS CLI 凭据，可以直接部署（我会先运行只读的身份检查确认账号和区域）
B. 还没有配，我稍后提供凭据或配置方式
C. 账号有权限限制（比如不能建 IAM 角色或 EC2），我稍后说明限制
X. Other (please specify)

[Answer]: A. 使用本机 AWS CLI 配置 `juyun`（账号 265389775966，IAM 用户 jiangzhixuan，区域 us-east-1），用户确认这是培训账号；`default` 配置的凭据已失效，不使用。

## Q7：IDE 接入（Skill + MCP）

Quick 先不接，改用 IDE 演示 Skill + MCP。

A. MCP 服务随后端一起部署到线上（HTTPS），演示用 Kiro 接入，另给 Claude Code 和 Codex 的配置说明；Skill 放在仓库里，演示时在 Kiro 里加载（推荐）
B. MCP 只在本机运行，演示时 IDE 连本机
C. MCP 走 AgentCore Gateway 托管，IDE 连 Gateway
X. Other (please specify)

[Answer]: A

## Q8：展示材料

展示时长 20 分钟，形式不限。

A. 这次交付里包含一份 HTML 展示页（业务场景、资源清单、迭代数据图表、可观测性截图、复盘），数据直接取自评估结果（推荐）
B. 只交付评估报告和截图，展示材料由团队自己做
X. Other (please specify)

[Answer]: A. 交付的 HTML 是网页版 PPT
