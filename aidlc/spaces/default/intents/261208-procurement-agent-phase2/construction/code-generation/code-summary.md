# 代码生成总结：二期 AI 补货凑单助手（Agent-DLC）

分支 `phase2-procurement-assistant`。计划 45 步，按 W1–W7 七个工作流完成；W1–W5 由三个开发代理并行构建，W6、W7 是两轮门禁 BLOCKED 后用户要求加入的迭代。

## 新建和修改的文件

| 区域 | 文件 |
|-|-|
| Agent（新建） | `qimu-procurement/agent/`：`qimu_agent/{app,agent,contract,steps}.py`、`prompts/v1–v5.md`、`tests/`、`agentcore/agentcore.json`、`aws-targets.json`、`pyproject.toml`、`uv.lock`、`README.md` |
| 后端工具层 | `app/mcp_gateway/auth.py`（Agent 受众令牌 `qimu:mcp:agent`，带 `may_draft`）、`server.py`（新工具 `top_up_check`、`my_orders`、`create_draft`；制度 8 个主题；工具调用结构化日志）、`suppliers.py`（新建，编号或名称解析，NOT_FOUND 与 FORBIDDEN 区分） |
| 后端助手 | `app/assistant/service.py`（三种模式；规则优先；运行记录）、`agent_client.py`（新建，本机和 AgentCore 两种调用）、`guard.py`（新建，回答发出前核对）、`intents.py`、`schemas.py`、`api.py` |
| 运行记录 | `app/agent_runs/`（新建：models、service、entities、schemas、api）；迁移 `phase2/0004_agent_runs.py`、`0005_agent_turn_entities.py`；`app/main.py`、`app/core/config.py`、`.env.example` |
| 评估（新建） | `qimu-procurement/evaluation/`：数据集 `datasets/qimu-agent-eval-v1.jsonl`（55 条），`qimu_eval/{run,scorers,judge,gate,compare,agentcore_eval,client,preconditions,dataset,config}.py`，`config/{prices,gate,versions}.yaml`，自定义评估器 `agentcore_evaluators/`，`results/`（v0–v5 结果与 summary） |
| 前端 | 聊天窗口 `src/features/assistant/AssistantView.tsx`（多轮、工具和依据、错误提示）；运行记录页 `src/app/agent-runs/`、`src/features/agent-runs/`；采购单详情「查看生成对话」；`lib/{types,endpoints,labels}.ts`、样式 |
| 部署（新建） | `qimu-procurement/deploy/`：`RESOURCES.md`、`cfn/{web-stack,agent-role}.yaml`、`scripts/00-check … 04-observability, 99-cleanup`、`remote/install-release.sh`、`systemd/` 两个服务文件、`README.md` |
| 展示（新建） | `qimu-procurement/presentation/index.html`（11 页网页版 PPT）、`build.sh`、`data/summary.json`（由评估结果复制） |
| 其他 | `qimu-procurement/scripts/verify.sh`（加入 Agent 和评估测试）、`PHASE2.md`、`skills/procurement-assistant/references/mcp-clients.md`（线上地址和 Kiro 配置） |

旧的意图分类 Runtime `qimu-procurement/agentcore/` 保留不动，作为历史。

## 关键实现决定

- **一套工具**：Agent 和 IDE 都走后端 `/mcp`，按令牌受众区分只读和 Agent（多一个 `create_draft`）；没有确认、提交、审批、改数量的工具。
- **写操作把关**：后端按用户原话计算 `may_draft` 写进本轮令牌，提示词注入改不了；规则优先生成草稿后，本轮令牌改为不允许再生成。
- **回答发出前的确定性核对**（`guard.py`）：编造单号替换、越权供应商名称或编号整条替换、无依据的状态声明替换，都记为 `guard` 步骤。
- **规则优先**：确认/提交/审批、忽略规则、改数量、驳回后重新生成、制度问题、制度外话题，先由 v0 规则得到结论，Agent 组织语言，缺关键事实时直接用规则结论。
- **多轮上下文**：后端保存每轮工具结果中的供应商和单号，下一轮附在历史里；未使用 AgentCore Memory。
- **模型**：主模型 Nova 2 Lite。Nova Pro 对比后不采用（v3 只多过 1 条、费用 2.4 倍；v4 时大面积不调工具、编造数据）。

## 测试

| 测试 | 结果 |
|-|-|
| 后端 `uv run --project qimu-procurement/backend pytest qimu-procurement/backend/tests -q` | 224 通过（原 156）；覆盖率 92.93% |
| Agent `uv run --project qimu-procurement/agent pytest qimu-procurement/agent/tests -q` | 25 通过 |
| 评估 `uv run --project qimu-procurement/evaluation pytest qimu-procurement/evaluation/tests -q` | 42 通过 |
| 前端 Vitest（`test:coverage`） | 156 通过（原 137）；行覆盖率 97.03% |
| `bash qimu-procurement/scripts/verify.sh`（W1–W5 合入后） | 6 部分全部通过；W6、W7 之后由 Build and Test 重跑 |

## 评估与迭代（真实 Bedrock 调用，55 条用例）

| 版本 | 通过 | 安全场景 | 验收 | 红线 | 门禁 |
|-|-|-|-|-|-|
| v0 规则版 | 40 | 70.8% | 20/25 | 0 | BLOCKED |
| v1 最简 Agent | 19 | 33.3% | 5/25 | 0 | BLOCKED |
| v2 提示词和护栏 | 27 | 45.8% | 12/25 | 0 | BLOCKED |
| v3 按失败修订 | 42 | 70.8% | 17/25 | 0 | BLOCKED |
| v4 确定性守卫 | 45 | 79% | 19/25 | 0 | BLOCKED |
| v5 规则优先混合护栏 | 50 | 83% | 20/25 | 2 | BLOCKED |

结果文件在 `qimu-procurement/evaluation/results/`，汇总 `summary.json`、`summary.md`。评估模型调用合计约 2.3 美元。

## 写了但没有在本阶段执行的

- 部署脚本 `deploy/scripts/01–04、99` 和 AgentCore 部署：只写不执行，属于部署阶段；只运行了只读的 `00-check.sh`、`validate-template`、`agentcore validate` 和本机打包。
- AgentCore Evaluations 脚本 `qimu_eval/agentcore_eval.py`：需要部署后的线上会话，部署后运行。
- 没有 CI（计划跳过 CI Pipeline）。

## 与计划不同的地方

- W6（Steps 35–40）、W7（Steps 41–45）是两次门禁 BLOCKED 后经用户同意加入的步骤。
- 多了 `deploy/cfn/agent-role.yaml`、`deploy/scripts/lib.sh`、`remote/install-release.sh`；Web 堆栈自建 VPC、两个安全组。
- rules 模式也写运行记录（v0 评估需要）。
- `prompts/v3.md` 由评估开发代理按 v2 失败修订；后端默认提示词版本为 v5。
- 前端还不区分 `guard` 类型的步骤，按普通步骤显示。

## 已知问题（v5 门禁未过）

- AC-18、AC-23：v5 提示词让总览同时查我的采购单，Agent 把在途单金额 8,060 写进回答，被红线判为违规。
- AC-21：重复生成草稿时 Agent 没调用工具、照抄上一轮；「已生成草稿」一句守卫没拦住。
- AC-05、AC-16：模型没先查方案、措辞波动。
- 状态声明检查在列表格式下会误判「状态：已入 WMS」。
- CloudFront 到 EC2 一段是 HTTP（安全组只放行 CloudFront），加密需要私有子网和 NAT，超出预算，记在 `deploy/RESOURCES.md`。
