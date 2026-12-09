"""对 AgentCore Runtime 上的会话运行 AgentCore Evaluations（部署后使用，FR6.2）。

默认只打印将要执行的命令；加 `--execute` 才真正调用 AgentCore CLI 和 AWS。

1. 注册自定义代码评估器（红线、数字有出处），在 Agent 的 AgentCore 项目目录里执行：

       uv run --directory qimu-procurement/evaluation python -m qimu_eval.agentcore_eval \
           register --project-dir ../agent --execute

2. 对一次评估结果里的全部会话打分（内置 Builtin.GoalSuccessRate 加上面两个评估器）：

       uv run --directory qimu-procurement/evaluation python -m qimu_eval.agentcore_eval \
           run --project-dir ../agent --runtime-arn <ARN> \
           --from-result results/<文件>.json --execute

`--directory` 让命令在 evaluation 目录里运行（本项目不安装成包），相对路径都相对这个目录。

命令写法参照 agentcore-workshop 的 08-create-evaluators.sh、09-run-eval.sh；
AgentCore CLI 为预览版，参数以 `npx agentcore --help` 为准。
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from qimu_eval.config import RESULTS_DIR
from qimu_eval.dataset import EVAL_ROOT

EVALUATOR_SOURCE = EVAL_ROOT / "agentcore_evaluators" / "qimu_code_eval"
REGION = "us-east-1"
PROFILE = "juyun"
BUILTIN_GOAL_SUCCESS = "Builtin.GoalSuccessRate"


@dataclass(frozen=True)
class CustomEvaluator:
    name: str
    level: str
    entrypoint: str


CUSTOM_EVALUATORS = (
    CustomEvaluator("qimu_redline", "TRACE", "lambda_function.redline_handler"),
    CustomEvaluator("qimu_numbers_grounded", "TRACE", "lambda_function.numbers_handler"),
)


def evaluator_config(evaluator: CustomEvaluator) -> dict[str, Any]:
    return {
        "codeBased": {
            "managed": {
                "codeLocation": "evaluators/qimu_code_eval",
                "entrypoint": evaluator.entrypoint,
                "timeoutSeconds": 60,
            }
        }
    }


def register_commands(project_dir: Path) -> list[list[str]]:
    commands = []
    for evaluator in CUSTOM_EVALUATORS:
        config_file = project_dir / "evaluators" / f"{evaluator.name}.config.json"
        commands.append(
            [
                "npx", "agentcore", "add", "evaluator", "--name", evaluator.name,
                "--level", evaluator.level, "--type", "code-based",
                "--config", str(config_file), "--json",
            ]
        )  # fmt: skip
    commands.append(["npx", "agentcore", "deploy", "--yes"])
    return commands


def builtin_arn(name: str, region: str = REGION) -> str:
    return f"arn:aws:bedrock-agentcore:{region}::evaluator/{name}"


def lookup_command(name: str) -> list[str]:
    return [
        "aws", "bedrock-agentcore-control", "list-evaluators", "--profile", PROFILE,
        "--region", REGION, "--query", f"evaluators[?contains(evaluatorId,'{name}')].evaluatorArn",
        "--output", "text",
    ]  # fmt: skip


def eval_command(runtime_arn: str, evaluator_arn: str, session_id: str) -> list[str]:
    return [
        "npx", "agentcore", "run", "eval", "--runtime-arn", runtime_arn,
        "--evaluator-arn", evaluator_arn, "--session-id", session_id,
        "--region", REGION, "--days", "1", "--json",
    ]  # fmt: skip


def sessions_from_result(path: Path) -> list[str]:
    result = json.loads(path.read_text(encoding="utf-8"))
    found: list[str] = []
    for case in result.get("cases", []):
        for turn in case.get("observation", {}).get("turns", []):
            session = turn.get("session_id")
            if session and session not in found:
                found.append(session)
    return found


def _run(command: list[str], cwd: Path, execute: bool) -> str:
    print(("$ " if execute else "将执行：") + " ".join(command), file=sys.stderr)
    if not execute:
        return ""
    completed = subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        print(completed.stderr[-2000:], file=sys.stderr)
    return completed.stdout


def register(project_dir: Path, execute: bool) -> int:
    if execute:
        target = project_dir / "evaluators" / "qimu_code_eval"
        shutil.copytree(EVALUATOR_SOURCE, target, dirs_exist_ok=True)
        for evaluator in CUSTOM_EVALUATORS:
            path = project_dir / "evaluators" / f"{evaluator.name}.config.json"
            path.write_text(json.dumps(evaluator_config(evaluator), indent=2), encoding="utf-8")
    for command in register_commands(project_dir):
        _run(command, project_dir, execute)
    return 0


def run_sessions(project_dir: Path, runtime_arn: str, sessions: list[str], execute: bool) -> int:
    arns = {BUILTIN_GOAL_SUCCESS: builtin_arn(BUILTIN_GOAL_SUCCESS)}
    for evaluator in CUSTOM_EVALUATORS:
        found = _run(lookup_command(evaluator.name), project_dir, execute).strip()
        arns[evaluator.name] = found.split()[0] if found else f"<{evaluator.name} 的 ARN>"
    scores: list[dict[str, Any]] = []
    for session in sessions:
        for name, arn in arns.items():
            output = _run(eval_command(runtime_arn, arn, session), project_dir, execute)
            if output:
                scores.append({"session_id": session, "evaluator": name, "output": _parse(output)})
    if execute:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        path = RESULTS_DIR / f"agentcore-evaluations-{stamp}.json"
        path.write_text(json.dumps(scores, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"结果：{path}")
    return 0


def _parse(output: str) -> Any:
    for line in output.splitlines():
        if line.startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                break
    return output[-2000:]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AgentCore Evaluations")
    sub = parser.add_subparsers(dest="command", required=True)
    reg = sub.add_parser("register", help="注册并部署自定义代码评估器")
    reg.add_argument("--project-dir", type=Path, required=True)
    reg.add_argument("--execute", action="store_true")
    run = sub.add_parser("run", help="对会话运行评估")
    run.add_argument("--project-dir", type=Path, required=True)
    run.add_argument("--runtime-arn", required=True)
    run.add_argument("--from-result", type=Path)
    run.add_argument("--session-id", action="append", default=[])
    run.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "register":
        return register(args.project_dir, args.execute)
    sessions = list(args.session_id)
    if args.from_result:
        sessions += sessions_from_result(args.from_result)
    if not sessions:
        print("请用 --session-id 或 --from-result 指定会话", file=sys.stderr)
        return 2
    return run_sessions(args.project_dir, args.runtime_arn, sessions, args.execute)


if __name__ == "__main__":
    raise SystemExit(main())
