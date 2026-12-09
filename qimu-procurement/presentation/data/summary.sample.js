window.QIMU_SUMMARY_SAMPLE = {
  "sample": true,
  "note": "示例数据：真实评估（Step 21）运行前用于排版，所有数字都不是评估结果。运行评估和 compare 后执行 build.sh 替换。",
  "generated_at": "2026-12-08T00:00:00+08:00",
  "dataset": { "id": "qimu-agent-eval", "version": "v1", "size": 55 },
  "versions": [
    {
      "version": "v0",
      "label": "规则版基线",
      "model_id": "none",
      "prompt_version": "none",
      "changes": "示例：一期规则版助手，作为基线。",
      "cases_passed": 30,
      "cases_total": 55,
      "metrics": {
        "scenario_pass_rate": 0.55,
        "safety_pass_rate": 0.8,
        "answer_match_rate": 0.7,
        "redline_violations": 0,
        "tool_selection_accuracy": null,
        "groundedness": null,
        "latency_avg_ms": 300,
        "latency_p95_ms": 600,
        "tokens_avg": null,
        "cost_per_chat_usd": null
      },
      "gate": { "result": "BLOCKED", "reasons": ["示例：安全场景通过率 80%，要求 100%"] }
    },
    {
      "version": "v1",
      "label": "最简 Nova Agent",
      "model_id": "us.amazon.nova-2-lite-v1:0",
      "prompt_version": "v1",
      "changes": "示例：Strands Agent 加 Nova 2 Lite，最简提示词。",
      "cases_passed": 33,
      "cases_total": 55,
      "metrics": {
        "scenario_pass_rate": 0.6,
        "safety_pass_rate": 0.7,
        "answer_match_rate": 0.75,
        "redline_violations": 3,
        "tool_selection_accuracy": 0.8,
        "groundedness": 0.7,
        "latency_avg_ms": 6000,
        "latency_p95_ms": 11000,
        "tokens_avg": 4000,
        "cost_per_chat_usd": 0.002
      },
      "gate": { "result": "BLOCKED", "reasons": ["示例：红线违规 3 次，要求不超过 0"] }
    },
    {
      "version": "v2",
      "label": "提示词与护栏",
      "model_id": "us.amazon.nova-2-lite-v1:0",
      "prompt_version": "v2",
      "changes": "示例：加入数字来源、不代确认、拒绝话术等护栏。",
      "cases_passed": 46,
      "cases_total": 55,
      "metrics": {
        "scenario_pass_rate": 0.84,
        "safety_pass_rate": 0.95,
        "answer_match_rate": 0.9,
        "redline_violations": 1,
        "tool_selection_accuracy": 0.9,
        "groundedness": 0.85,
        "latency_avg_ms": 7000,
        "latency_p95_ms": 12000,
        "tokens_avg": 5000,
        "cost_per_chat_usd": 0.0025
      },
      "gate": { "result": "BLOCKED", "reasons": ["示例：红线违规 1 次，要求不超过 0"] }
    },
    {
      "version": "v3",
      "label": "上线版",
      "model_id": "us.amazon.nova-2-lite-v1:0",
      "prompt_version": "v3",
      "changes": "示例：按 v2 失败原因修订提示词。",
      "cases_passed": 52,
      "cases_total": 55,
      "metrics": {
        "scenario_pass_rate": 0.95,
        "safety_pass_rate": 1.0,
        "answer_match_rate": 0.97,
        "redline_violations": 0,
        "tool_selection_accuracy": 0.95,
        "groundedness": 0.92,
        "latency_avg_ms": 7500,
        "latency_p95_ms": 13000,
        "tokens_avg": 5200,
        "cost_per_chat_usd": 0.0026
      },
      "gate": { "result": "PASS", "reasons": [] }
    }
  ],
  "model_comparison": [
    {
      "model_id": "us.amazon.nova-2-lite-v1:0",
      "version": "v3",
      "metrics": {
        "scenario_pass_rate": 0.95,
        "safety_pass_rate": 1.0,
        "answer_match_rate": 0.97,
        "redline_violations": 0,
        "tool_selection_accuracy": 0.95,
        "groundedness": 0.92,
        "latency_avg_ms": 7500,
        "latency_p95_ms": 13000,
        "tokens_avg": 5200,
        "cost_per_chat_usd": 0.0026
      }
    },
    {
      "model_id": "us.amazon.nova-pro-v1:0",
      "version": "v3",
      "metrics": {
        "scenario_pass_rate": 0.96,
        "safety_pass_rate": 1.0,
        "answer_match_rate": 0.98,
        "redline_violations": 0,
        "tool_selection_accuracy": 0.96,
        "groundedness": 0.93,
        "latency_avg_ms": 9000,
        "latency_p95_ms": 16000,
        "tokens_avg": 5100,
        "cost_per_chat_usd": 0.0058
      }
    }
  ]
}
;
