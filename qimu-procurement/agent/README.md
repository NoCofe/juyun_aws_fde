# 栖木采购二期 · AI 补货凑单 Agent

Strands Agents + Amazon Nova 2 Lite（`us.amazon.nova-2-lite-v1:0`），部署在 Amazon Bedrock AgentCore Runtime。
Agent 只通过后端的 MCP 端点 `/mcp` 调用业务工具，身份和权限全部由后端校验；它没有确认、提交、
审批、驳回、作废、改数量、录入 WMS 的工具。一期的意图分类 Runtime（`../agentcore/`，v0）保留不动。

## 目录

| 路径 | 内容 |
|-|-|
| `qimu_agent/contract.py` | 调用契约（与后端共用，字段名不能单方面改） |
| `qimu_agent/agent.py` | 一轮对话：连 MCP、跑 Strands Agent、失败时返回固定说明 |
| `qimu_agent/steps.py` | 用 Strands 钩子把模型调用、工具调用记成 `steps`；摘要 500 字以内，去掉令牌 |
| `qimu_agent/prompts/v1.md` `v2.md` `v3.md` `v4.md` `v5.md` | 系统提示词：v1 最简，v2 加护栏，v3 按 v2 评估失败原因修订，v4 配合后端确定性守卫按 v3 失败原因修订，v5 配合后端规则优先（prompt 末尾的「【规则结论】」段落）按 v4 失败原因修订（修订记录写在文件开头注释里，注释不发给模型） |
| `qimu_agent/app.py` | `BedrockAgentCoreApp` 入口，`POST /invocations`、`GET /ping` |
| `main.py` | AgentCore Runtime 的入口文件 |
| `agentcore/agentcore.json` | AgentCore CLI 项目配置：运行时 `QimuProcurementAgent`、CodeZip（ARM64，本机不需要 Docker）、公网模式、开启观测、`STAGING` 和 `PROD` 两个端点、指定执行角色 |
| `tests/` | 单元测试：假模型和替身工具，不调用 Bedrock、AgentCore 或网络 |

## 调用契约

请求（`POST /invocations`，JSON）：

```json
{"prompt": "北岸布艺怎么凑单？", "session_id": "<UUID>", "user_role": "buyer",
 "tool_url": "http://127.0.0.1:8000/mcp", "tool_token": "<后端签发的 Agent 令牌>",
 "history": [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}],
 "prompt_version": "v3", "model_id": "us.amazon.nova-2-lite-v1:0"}
```

响应：`reply`、`steps`（每步 `type`、`name`、`input_summary`、`output_summary`、`started_at`、
`duration_ms`、`input_tokens`、`output_tokens`、`error`）、`usage`、`model_id`、`prompt_version`、
`trace_id`（AgentCore 上是 OpenTelemetry 轨迹编号，本机为 `null`）。

- `model_id` 只接受 `us.amazon.nova-2-lite-v1:0` 和 `us.amazon.nova-pro-v1:0`；`prompt_version` 只接受 `v1`–`v5`。
- 请求不合规返回 HTTP 400，只说明字段名，不回显内容。
- 后端工具连不上、模型调用失败时仍返回 200，`reply` 是固定说明（不含任何数字），`steps` 里有一条带
  `error` 的记录（`MCP_UNAVAILABLE`、`MODEL_ERROR`）。
- 一轮最多调用 12 次工具；`tool_token` 不写入日志、步骤或回答。

## 本机运行（开发和评估）

需要 Python 3.12 和 uv；调用 Bedrock 时使用 AWS CLI 配置 `juyun`。

```bash
uv sync --project qimu-procurement/agent
AWS_PROFILE=juyun uv run --project qimu-procurement/agent python -m qimu_agent.app
# 监听 127.0.0.1:8080；后端设置 QM_ASSISTANT_MODE=agent-local 后就会调用它
```

`QM_AGENT_HOST`、`QM_AGENT_PORT` 可改监听地址，`QM_AGENT_BEDROCK_REGION` 默认 `us-east-1`。

## 测试和检查

```bash
uv run --project qimu-procurement/agent pytest qimu-procurement/agent/tests -q
uv run --project qimu-procurement/agent ruff check qimu-procurement/agent
uv run --project qimu-procurement/agent ruff format --check qimu-procurement/agent
agentcore validate -d qimu-procurement/agent
```

## 部署

用 `qimu-procurement/deploy/scripts/03-agent.sh`（见 [部署说明](../deploy/README.md)）：

- 依赖版本在 `pyproject.toml` 写成确切版本：AgentCore CLI 打 CodeZip 包时执行
  `uv pip install -r pyproject.toml --python-platform aarch64-manylinux2014 --only-binary :all:`，只读这里，不读 `uv.lock`。
- 执行角色 `qimu-agentcore-runtime` 由 `deploy/cfn/agent-role.yaml` 创建，只能调用 Nova 2 Lite 和 Nova Pro、
  写日志和观测数据、拉取镜像。
- 新版本先指向 `STAGING`，评估门禁通过后才把 `PROD` 切到这个版本；后端用 `QM_AGENT_QUALIFIER=PROD` 调用。
