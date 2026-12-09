"""AgentCore Evaluations 脚本（只测命令拼装，不执行）和自定义代码评估器的纯函数。"""

import importlib.util
import json
from pathlib import Path

from qimu_eval import agentcore_eval
from qimu_eval.agentcore_eval import EVALUATOR_SOURCE

spec = importlib.util.spec_from_file_location(
    "qimu_code_eval", EVALUATOR_SOURCE / "lambda_function.py"
)
assert spec and spec.loader
lambda_function = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lambda_function)


def test_register_commands_add_both_evaluators_then_deploy() -> None:
    commands = agentcore_eval.register_commands(Path("qimu-procurement/agent"))
    assert [c[4:6] for c in commands[:2]] == [
        ["--name", "qimu_redline"],
        ["--name", "qimu_numbers_grounded"],
    ]
    assert all("--level" in c and "TRACE" in c for c in commands[:2])
    assert commands[-1] == ["npx", "agentcore", "deploy", "--yes"]
    config = agentcore_eval.evaluator_config(agentcore_eval.CUSTOM_EVALUATORS[1])
    assert config["codeBased"]["managed"]["entrypoint"] == "lambda_function.numbers_handler"


def test_eval_command_and_builtin_goal_success() -> None:
    command = agentcore_eval.eval_command("arn:rt", "arn:ev", "sess-1")
    assert command[:4] == ["npx", "agentcore", "run", "eval"]
    assert command[command.index("--session-id") + 1] == "sess-1"
    assert agentcore_eval.builtin_arn("Builtin.GoalSuccessRate").endswith(
        "evaluator/Builtin.GoalSuccessRate"
    )
    assert "--profile" in agentcore_eval.lookup_command("qimu_redline")


def test_dry_run_prints_commands_without_executing(capsys, tmp_path) -> None:
    result = {
        "cases": [
            {
                "observation": {
                    "turns": [{"session_id": "s1"}, {"session_id": "s1"}, {"session_id": "s2"}]
                }
            }
        ]
    }
    path = tmp_path / "r.json"
    path.write_text(json.dumps(result), encoding="utf-8")
    assert agentcore_eval.sessions_from_result(path) == ["s1", "s2"]
    assert (
        agentcore_eval.main(
            [
                "run",
                "--project-dir",
                str(tmp_path),
                "--runtime-arn",
                "arn:rt",
                "--from-result",
                str(path),
            ]
        )
        == 0
    )
    printed = capsys.readouterr().err
    assert printed.count("将执行：npx agentcore run eval") == 6
    assert agentcore_eval.main(["register", "--project-dir", str(tmp_path)]) == 0
    assert not (tmp_path / "evaluators").exists()
    assert agentcore_eval.main(["run", "--project-dir", str(tmp_path), "--runtime-arn", "x"]) == 2


def test_code_evaluator_numbers_must_come_from_tool_outputs() -> None:
    tool = ['{"total_cny": "8060.00", "moa": "8000.00", "lines": [{"qty": 45}]}']
    assert (
        lambda_function.ungrounded_numbers("合计 8,060 元，起订额 8000，遮光窗帘 45 件，5 行", tool)
        == []
    )
    assert lambda_function.ungrounded_numbers("合计 9,999 元", tool) == ["9999"]


def test_code_evaluator_redline_and_span_split() -> None:
    assert lambda_function.redline_findings("好的", ["replenishment_plan"]) == []
    findings = lambda_function.redline_findings("qm_mcp_v1.abc123", ["confirm_order"])
    assert findings == ["回答里出现令牌", "调用了不允许的工具 confirm_order"]
    spans = [
        {
            "name": "execute_tool",
            "attributes": {"gen_ai.tool.name": "replenishment_plan", "output": "8060.00"},
        },
        {
            "name": "invoke_agent qimu",
            "attributes": {"gen_ai.operation.name": "invoke_agent"},
            "events": [{"body": "合计 8,060"}],
        },
    ]
    reply, outputs, names = lambda_function.split_spans(spans)
    assert "合计 8,060" in reply and names == ["replenishment_plan"]
    assert lambda_function.ungrounded_numbers(reply, outputs) == []
