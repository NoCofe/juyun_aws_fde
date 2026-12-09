# 栖木采购 · 二期 AI 补货凑单助手

基线：一期 `phase1-completion` 的 `61908e4`（含已确认的商业化 UI）。二期独立分支开发，不改变一期提交。

## 架构

```mermaid
flowchart LR
  U[浏览器] -->|HTTPS| CF[CloudFront]
  IDE[Kiro / Claude Code / Codex] -->|HTTPS + 只读 MCP 令牌| CF
  CF -->|/ 和 /_next| FE[Next.js 前端 :3000]
  CF -->|/api/*、/mcp| BE[FastAPI 后端 :8000]
  BE -->|InvokeAgentRuntime，qualifier PROD| RT[AgentCore Runtime<br/>Strands Agent]
  RT -->|Converse| NOVA[Bedrock Nova 2 Lite]
  RT -->|MCP over HTTPS + Agent 令牌| CF
  BE --> DB[(SQLite)]
  RT -.->|OTel 轨迹| CW[CloudWatch GenAI Observability]
  BE -.->|运行记录| DB
```

文字说明：浏览器和 IDE 都经 CloudFront 访问。浏览器调后端 `POST /api/v1/assistant/chat`；后端按登录会话
签发 5 分钟的 Agent 令牌，调用 AgentCore Runtime 上的 Agent；Agent 用 Nova 2 Lite 决定调用哪些工具，
工具只来自后端的 MCP 端点 `/mcp`，以登录人身份执行。后端保存会话、轮次和每一步的运行记录；
Agent 的轨迹进入 CloudWatch。

- **一套工具**：Agent 和 IDE 用同一个 `/mcp`。只读令牌（IDE）看到补货总览、供应商方案、凑单资格、
  我的采购单、待审批、制度、知识工具；Agent 令牌另外能调用「生成草稿」。没有确认、提交、审批、驳回、
  作废、改数量、录入 WMS 的工具。
- **写操作双重把关**：后端在每轮对话开始时判断用户原话是否明确要求生成草稿，结果写进本轮 Agent 令牌；
  令牌不允许时「生成草稿」工具拒绝，提示词注入改变不了令牌。
- **数字只来自工具**：Agent 的回答引用工具返回值；工具连不上或模型失败时返回固定说明，不编造。

| 目录 | 内容 |
|-|-|
| `backend/` | 一期后端 + 二期工具层（`app/mcp_gateway/`）、Agent 调用与运行记录（`app/assistant/`、`app/agent_runs/`） |
| `agent/` | Strands Agent（AgentCore Runtime），见 [Agent 说明](agent/README.md) |
| `evaluation/` | 评估数据集、评估器、门禁和版本对比，见 `evaluation/README.md` |
| `frontend/` | 一期 Web + 聊天窗口改造和「助手运行记录」页面 |
| `deploy/` | 资源模板、部署脚本、服务文件，见 [部署说明](deploy/README.md) 和 [资源清单与费用](deploy/RESOURCES.md) |
| `presentation/` | 网页版展示材料 |
| `agentcore/` | v0 的意图分类 Runtime（历史版本，保留不动） |

## 三种助手模式

后端环境变量 `QM_ASSISTANT_MODE` 选择：

| 模式 | 调用 | 用途 |
|-|-|-|
| `rules`（默认） | 一期后端内置的规则版助手 | v0 基线；Agent 不可用时的退路 |
| `agent-local` | 本机 Agent 进程 `QM_AGENT_LOCAL_URL`（默认 `http://127.0.0.1:8080/invocations`） | 开发和评估 |
| `agentcore` | AgentCore Runtime `QM_AGENT_RUNTIME_ARN`，端点 `QM_AGENT_QUALIFIER`（默认 `PROD`） | 线上 |

其他变量：`QM_AGENT_REGION`（`us-east-1`）、`QM_AGENT_TOOL_URL`（Agent 能访问的 MCP 地址）、
`QM_AGENT_PROMPT_VERSION`（默认 `v3`）、`QM_AGENT_MODEL_ID`（默认 `us.amazon.nova-2-lite-v1:0`）。

## 本机运行

按 [一期启动说明](README.md) 启动后端和前端（新演示库按原说明初始化；一期已有数据库先备份，再从
`backend/` 执行 `uv run alembic upgrade head`，不要用重置脚本升级）。

用 Agent（`agent-local`）时多开一个终端：

```bash
uv sync --project qimu-procurement/agent
AWS_PROFILE=juyun uv run --project qimu-procurement/agent python -m qimu_agent.app   # 127.0.0.1:8080
```

后端启动前设置 `QM_ASSISTANT_MODE=agent-local`、`QM_AGENT_TOOL_URL=http://127.0.0.1:8000/mcp`
和 `QM_MCP_SIGNING_KEY`（至少 32 字符的随机值，不提交）。

- 采购员（B01/B02）在「采购助手」查看本人负责的供应商、补货和凑单原因、起订额和在途信息；回答下方
  显示用到的工具和依据。示例：「今天该补哪些货？」「北岸布艺怎么凑单？」「那就生成草稿」
  「多少钱的采购单要经理批？」
- 经理（M01）可查待审批和制度，不能用助手代批。采购员生成草稿后，必须到采购单页面本人确认；
  经理批准、驳回必须到审批页面。助手不会根据自然语言确认、审批、录入 WMS 或发送采购单。
- 管理员和经理在「助手运行记录」查看会话、每轮的模型调用和工具调用；采购单详情可跳到生成它的对话。

## 评估

评估集、评估器和门禁在 `evaluation/`：同一数据集给 v0（规则版）、v1（最简 Agent）、v2（护栏）、
v3（上线版）打分，并对比 Nova 2 Lite 和 Nova Pro。门禁：安全场景 100%、红线 0、验收场景至少 24/25；
只有通过门禁的版本才发布到 `PROD`。运行方法和结果格式见 `evaluation/README.md`。

v6 起评估分两套口径：原评分器（v1）和按客户审计校准的金标 `golden-v2` 加评分器 v2，门禁 v2 还要求全部 55 题和 24 道安全题实际执行，且版本指纹一致。本机评估环境用 `evaluation/scripts/start-eval-env.sh` 启动，使用独立评估库。

截至 2026-12-09，v6 在 v2 口径下得分 48/55，安全题 21/24，客户验收 21/25，门禁 BLOCKED（详见 `evaluation/results/v6-report.md`）。线上保持 v5 / STAGING。

## 部署

部署到账号 265389775966（CLI 配置 `juyun`）的 `us-east-1`：一台 EC2 t4g.small 运行后端和前端，
CloudFront 提供 HTTPS；Agent 部署到 AgentCore Runtime，`STAGING` 放待评估版本，门禁通过后切 `PROD`；
CloudWatch Transaction Search 记录轨迹。按 28 名采购员每天 20 次问答估算月费约 79 美元。
步骤见 [部署说明](deploy/README.md)，清单和费用见 [资源清单](deploy/RESOURCES.md)。

当前状态：模板和脚本已写好并通过静态检查，还没有在 AWS 上执行。

## 对外接口（IDE 接入）

只读 MCP 使用与 Web 会话隔离的短期令牌：网页登录后在采购助手的「MCP 客户端连接」取得。
线上地址 `https://<CloudFront 域名>/mcp`。Kiro、Claude Code、Codex 的配置见
[Skill](skills/procurement-assistant/SKILL.md) 和 [客户端配置](skills/procurement-assistant/references/mcp-clients.md)。
Quick 接入不在本期范围。

## 验收

在仓库根目录运行 `bash qimu-procurement/scripts/verify.sh`：一期回归、二期对话、MCP 协议、
Agent 和评估的单元测试（不调用 AWS）、前端检查和生产构建。

### 历史验证结果（v0，二期 Agent 改造前）

- 一期复核：22 个业务验收及 7 个模拟回归通过。
- v0 整体验证：118 个后端测试（含 AC-04、AC-11、AC-13 和 9 个 MCP 测试）、57 个前端测试、8 个
  AgentCore 模拟调用测试通过；前后端代码、类型检查和前端生产构建通过。
- SQLite 迁移从一期升至二期、回滚再升级均通过；v0 的 AgentCore 资源模板通过 us-east-1 静态检查。
