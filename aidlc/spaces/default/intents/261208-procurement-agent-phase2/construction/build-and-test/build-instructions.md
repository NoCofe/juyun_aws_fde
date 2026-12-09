# 构建说明：二期 AI 补货凑单助手

依据：`construction/code-generation/` 下的 `code-generation-plan.md`、`unit-test-instructions.md`、`code-summary.md`，以及 `qimu-procurement/PHASE2.md`、`agent/README.md`、`evaluation/README.md`、`deploy/README.md`。所有命令从工作区根目录执行，分支 `phase2-procurement-assistant`。

## 前置条件

- Python 3.12、uv 0.10 以上；Node.js 24、npm 11
- 调用 Bedrock 或部署时：AWS CLI v2，配置 `juyun`（账号 265389775966，区域 `us-east-1`），AgentCore CLI `@aws/agentcore` 1.0.0-preview.33
- 本机不需要 Docker（AgentCore 用 CodeZip 打包）

## 安装依赖

```bash
uv sync --project qimu-procurement/backend --locked
uv sync --project qimu-procurement/agent --locked
uv sync --project qimu-procurement/evaluation --locked
npm --prefix qimu-procurement/frontend ci
```

## 环境变量（只放环境或 `backend/.env`，不提交）

| 变量 | 用途 |
|-|-|
| `QM_DEMO_PASSWORD` | 测试账号初始密码（至少 8 位） |
| `QM_MCP_SIGNING_KEY` | MCP 和 Agent 令牌签名密钥（至少 32 字符） |
| `QM_DATABASE_URL` | 数据库，默认 `backend/.data/qimu.db` |
| `QM_ASSISTANT_MODE` | `rules`（v0）、`agent-local`（本机 Agent）、`agentcore`（线上） |
| `QM_AGENT_LOCAL_URL` | 本机 Agent 地址，默认 `http://127.0.0.1:8080/invocations` |
| `QM_AGENT_TOOL_URL`、`QM_MCP_ALLOWED_HOSTS` | Agent 回调的 MCP 地址和允许的主机 |
| `QM_AGENT_RUNTIME_ARN`、`QM_AGENT_QUALIFIER`、`QM_AGENT_REGION` | AgentCore 运行时、端点（STAGING 或 PROD）、区域 |
| `QM_AGENT_PROMPT_VERSION`、`QM_AGENT_MODEL_ID` | 默认 `v5`、`us.amazon.nova-2-lite-v1:0` |

## 本机运行

```bash
# 后端（在 qimu-procurement/backend 下）
uv run alembic upgrade head
uv run python -m app.seed reset
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000

# Agent（在 qimu-procurement/agent 下，需要 AWS_PROFILE=juyun）
AWS_PROFILE=juyun AWS_REGION=us-east-1 uv run python -m qimu_agent.app

# 前端
npm --prefix qimu-procurement/frontend run build
npm --prefix qimu-procurement/frontend run start
```

本机端口 3000、8000 已被别的项目占用时，换端口并相应设置 `QM_BACKEND_URL`（前端构建时读取）、`QM_AGENT_LOCAL_URL`、`QM_AGENT_TOOL_URL`、`QM_MCP_ALLOWED_HOSTS`。

## 构建和检查

```bash
bash qimu-procurement/scripts/verify.sh
```

依次运行：后端 Ruff、mypy、pytest（覆盖率不低于 80%）；知识案例独立复算；旧意图分类 Runtime 测试；Agent 测试；评估 Ruff 和测试；前端 ESLint、TypeScript、Vitest（覆盖率不低于 80%）和生产构建。最后一行 `== 验证通过（6 部分） ==`。

## 评估（调用 Bedrock，有费用）

```bash
AWS_PROFILE=juyun QM_DEMO_PASSWORD=*** uv run --directory qimu-procurement/evaluation python -m qimu_eval.run --version v5 --base-url http://127.0.0.1:<后端端口>
uv run --directory qimu-procurement/evaluation python -m qimu_eval.compare --compare-version v4
uv run --directory qimu-procurement/evaluation python -m qimu_eval.gate results/<结果文件>.json
bash qimu-procurement/presentation/build.sh
```

## 部署前的静态检查

```bash
aws cloudformation validate-template --profile juyun --region us-east-1 --template-body file://qimu-procurement/deploy/cfn/web-stack.yaml
aws cloudformation validate-template --profile juyun --region us-east-1 --template-body file://qimu-procurement/deploy/cfn/agent-role.yaml
agentcore validate -d qimu-procurement/agent
bash qimu-procurement/deploy/scripts/00-check.sh
```

## 常见问题

- **前端测试在工作区根目录报 `Cannot find package '@/...'`**：用 `npm --prefix qimu-procurement/frontend run test -- <路径>`，让 Vitest 读取前端的配置；直接 `npm exec -- vitest` 会从根目录启动、读不到别名。
- **评估报 `No module named 'qimu_eval'`**：评估项目不安装成包，用 `uv run --directory qimu-procurement/evaluation`。
- **数据库缺表**：运行 `uv run alembic upgrade head`（二期新增迁移 0004、0005）。
- **Agent 回答「暂时无法回答」**：检查 `QM_MCP_SIGNING_KEY` 是否设置、`QM_AGENT_TOOL_URL` 是否能从 Agent 访问、`QM_MCP_ALLOWED_HOSTS` 是否包含该主机。
