# 跨单元追溯：二期 AI 补货凑单助手

来源：`aidlc/engine sensor-traceability --stage build-and-test` 的输出（2026-12-09）。本次工作没有拆单元，代码生成作为一个整体记录。

## 结论：通过

44 个需求编号（FR1.1–FR9.2、NFR1–NFR8）都有实现位置；没有未覆盖的编号，没有交给其他单元却没人实现的编号。FR5.3（Quick 接入）按需求第 6 节标为不适用。

注意：「有实现位置」不等于「达到目标」。安全、正确性相关的需求（FR3.2、NFR1、NFR2）已实现，但评估门禁显示目标没有达到，见 `test-results.md` 和 `build-and-test-summary.md`。

| 需求 | 实现位置 |
|-|-|
| FR1.1 | `qimu-procurement/agent/qimu_agent/agent.py` |
| FR1.2、FR4.1、FR4.2、FR5.1 | `qimu-procurement/backend/app/mcp_gateway/server.py` |
| FR1.3 | `qimu-procurement/backend/app/mcp_gateway/auth.py` |
| FR1.4、FR1.7、NFR1 | `qimu-procurement/backend/app/assistant/guard.py` |
| FR1.5、FR3.3、FR7.2、NFR5 | `qimu-procurement/backend/app/agent_runs/service.py` |
| FR1.6、FR3.1 | `qimu-procurement/backend/app/assistant/service.py` |
| FR1.8、NFR4 | `qimu-procurement/backend/app/assistant/agent_client.py` |
| FR2.1–FR2.3 | `qimu-procurement/frontend/src/features/assistant/AssistantView.tsx` |
| FR3.2、FR6.1 | `qimu-procurement/evaluation/datasets/qimu-agent-eval-v1.jsonl` |
| FR5.2 | `qimu-procurement/skills/procurement-assistant/references/mcp-clients.md` |
| FR5.3 | 不适用：Quick 接入不在本次范围 |
| FR6.2、FR6.3、NFR2、NFR3 | `qimu-procurement/evaluation/qimu_eval/scorers.py` |
| FR6.4 | `qimu-procurement/agent/qimu_agent/prompts/v5.md` |
| FR6.5 | `qimu-procurement/evaluation/qimu_eval/compare.py` |
| FR6.6 | `qimu-procurement/evaluation/qimu_eval/gate.py` |
| FR7.1 | `qimu-procurement/agent/agentcore/agentcore.json` |
| FR7.3 | `qimu-procurement/frontend/src/features/agent-runs/AgentRunDetailView.tsx` |
| FR7.4、NFR8 | `qimu-procurement/backend/app/agent_runs/api.py` |
| FR8.1 | `qimu-procurement/deploy/cfn/web-stack.yaml` |
| FR8.2 | `qimu-procurement/deploy/scripts/03-agent.sh` |
| FR8.3 | `qimu-procurement/deploy/scripts/02-app-release.sh` |
| FR8.4、NFR7 | `qimu-procurement/deploy/RESOURCES.md` |
| FR8.5 | `qimu-procurement/deploy/cfn/agent-role.yaml` |
| FR9.1 | `qimu-procurement/presentation/index.html` |
| FR9.2 | `qimu-procurement/presentation/build.sh` |
| NFR6 | `qimu-procurement/evaluation/qimu_eval/run.py` |
