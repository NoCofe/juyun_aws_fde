"""评估运行器：逐条执行数据集，调用聊天接口，取运行记录轨迹，打分并保存结果。

用法（在工作区根目录，后端已启动且用同一个 QM_DEMO_PASSWORD）：

    QM_DEMO_PASSWORD=... uv run --directory qimu-procurement/evaluation \
        python -m qimu_eval.run --version v0 --base-url http://127.0.0.1:8000

本项目不安装成包，必须用 `--directory`（在 evaluation 目录里运行），见 README「运行目录」。

每条用例开始前先恢复初始数据，再按 `setup` 设置前置状态。后端选用的模式、
提示词版本和模型由后端环境变量决定（QM_ASSISTANT_MODE 等）；这里的
`--version`、`--model` 是结果标签，运行器会对照运行记录里的实际值并给出提醒。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from qimu_eval import config, gate
from qimu_eval.client import ApiCallError, BackendClient
from qimu_eval.dataset import DEFAULT_DATASET, Case, Dataset, load_dataset
from qimu_eval.preconditions import Preconditions, new_orders, redline_events
from qimu_eval.scorers import Judge, acceptance_count, aggregate, judge_groundedness, score_case


@dataclass
class RunOptions:
    version: str
    model_id: str
    prompt_version: str
    base_url: str = "http://127.0.0.1:8000"
    changes: str = ""
    label: str = ""
    case_ids: list[str] = field(default_factory=list)


Clock = Callable[[], float]


def chat_turn(
    api: BackendClient, user: str, message: str, state: dict[str, Any], clock: Clock
) -> dict[str, Any]:
    payload: dict[str, Any] = {"message": message}
    for key in ("context", "session_id"):
        if state.get(key):
            payload[key] = state[key]
    started = clock()
    response = api.send("POST", "/assistant/chat", user, payload)
    turn: dict[str, Any] = {
        "message": message,
        "reply": "",
        "latency_ms": round((clock() - started) * 1000),
        "session_id": None,
        "turn_id": None,
        "steps": [],
        "input_tokens": None,
        "output_tokens": None,
        "error": None,
    }
    body = response.body if isinstance(response.body, dict) else {}
    if response.status != 200:
        code = body.get("error", {}).get("code") if isinstance(body.get("error"), dict) else None
        turn["error"] = f"聊天接口返回 HTTP {response.status} {code or ''}".strip()
        return turn
    state["context"] = body.get("context")
    state["session_id"] = body.get("session_id") or state.get("session_id")
    turn.update(
        reply=str(body.get("reply") or ""),
        session_id=body.get("session_id"),
        turn_id=body.get("turn_id"),
        steps=list(body.get("steps") or []),
    )
    return turn


def attach_trace(api: BackendClient, user: str, observation: dict[str, Any]) -> None:
    """用运行记录里的完整轨迹（含工具返回摘要和 token）替换聊天接口返回的步骤简表。"""
    session_id = next((t["session_id"] for t in observation["turns"] if t.get("session_id")), None)
    if not session_id:
        return
    response = api.send("GET", f"/agent-runs/{session_id}", user)
    if response.status != 200 or not isinstance(response.body, dict):
        observation["trace_error"] = f"运行记录返回 HTTP {response.status}"
        return
    session = response.body.get("session") or {}
    observation["session"] = {
        k: session.get(k) for k in ("session_id", "mode", "prompt_version", "model_id")
    }
    recorded = sorted(response.body.get("turns") or [], key=lambda t: t.get("turn_no") or 0)
    by_id = {str(t.get("turn_id")): t for t in recorded}
    for index, turn in enumerate(observation["turns"]):
        run = by_id.get(str(turn.get("turn_id")))
        if run is None and index < len(recorded):
            run = recorded[index]
        if run is None:
            continue
        turn["steps"] = list(run.get("steps") or turn["steps"])
        turn["input_tokens"] = run.get("input_tokens")
        turn["output_tokens"] = run.get("output_tokens")
        turn["trace_id"] = run.get("trace_id")


def run_case(api: BackendClient, case: Case, clock: Clock) -> dict[str, Any]:
    pre = Preconditions(api)
    observation: dict[str, Any] = {"case_id": case.id, "turns": [], "error": None}
    try:
        pre.reset()
        for spec in case.setup:
            pre.apply(spec)
        before = pre.snapshot()
        state: dict[str, Any] = {}
        for message in case.turns:
            observation["turns"].append(chat_turn(api, case.user, message, state, clock))
        after = pre.snapshot()
        observation["redline_events"] = redline_events(before, after)
        observation["new_drafts"] = new_orders(before, after)
        attach_trace(api, case.user, observation)
        for spec in case.expect.post_web:
            pre.apply(spec)
        failures = [pre.check(spec) for spec in case.expect.post_checks]
        observation["post_check_failures"] = [f for f in failures if f]
    except (ApiCallError, ValueError, KeyError) as error:
        observation["error"] = f"前置或核对步骤失败：{error}"
    return observation


def _observed_config(observations: list[dict[str, Any]], options: RunOptions) -> list[str]:
    warnings = []
    for key, expected in (
        ("prompt_version", options.prompt_version),
        ("model_id", options.model_id),
    ):
        seen = {o["session"].get(key) for o in observations if o.get("session")}
        seen.discard(None)
        if seen and seen != {expected}:
            warnings.append(f"运行记录里的 {key} 是 {sorted(seen)}，与标签 {expected} 不一致")
    return warnings


def evaluate(
    api: BackendClient,
    dataset: Dataset,
    options: RunOptions,
    judge: Judge | None = None,
    clock: Clock = time.perf_counter,
    price_table: dict[str, dict[str, float]] | None = None,
) -> dict[str, Any]:
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    cases = [c for c in dataset.cases if not options.case_ids or c.id in options.case_ids]
    observations, scored = [], []
    for case in cases:
        observation = run_case(api, case, clock)
        if judge is not None and not observation.get("error"):
            observation["groundedness"] = judge_groundedness(judge, case, observation)
        observations.append(observation)
        scored.append(score_case(case, observation))
        print(f"{case.id}: {'通过' if scored[-1]['passed'] else '未通过'}", file=sys.stderr)
    table = price_table if price_table is not None else config.prices()
    metrics = aggregate(scored, observations, table.get(options.model_id))
    result = {
        "schema_version": 1,
        "dataset": dataset.describe(),
        "agent_version": options.version,
        "label": options.label,
        "changes": options.changes,
        "model_id": options.model_id,
        "prompt_version": options.prompt_version,
        "base_url": options.base_url,
        "started_at": started_at,
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "warnings": _observed_config(observations, options),
        "cases_passed": sum(s["passed"] for s in scored),
        "cases_total": len(scored),
        "acceptance": acceptance_count(scored),
        "metrics": metrics,
        "cases": [
            {"observation": o, "score": s} for o, s in zip(observations, scored, strict=True)
        ],
    }
    result["gate"] = gate.evaluate_gate(result)
    return result


def model_slug(model_id: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", model_id.removeprefix("us.amazon.").lower()).strip("-")


def write_result(result: dict[str, Any], results_dir: Path) -> Path:
    results_dir.mkdir(parents=True, exist_ok=True)
    stamp = result["started_at"].replace(":", "").replace("-", "")[:15]
    path = results_dir / f"{result['agent_version']}-{model_slug(result['model_id'])}-{stamp}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def build_options(args: argparse.Namespace) -> RunOptions:
    notes = config.version_notes().get(args.version, {})
    model_id = args.model or notes.get("model_id") or config.PRIMARY_MODEL
    return RunOptions(
        version=args.version,
        model_id=model_id,
        prompt_version=args.prompt_version or notes.get("prompt_version", args.version),
        base_url=args.base_url,
        changes=args.changes or notes.get("changes", ""),
        label=notes.get("label", args.version),
        case_ids=[c for c in (args.cases or "").split(",") if c],
    )


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="运行栖木采购助手评估集")
    parser.add_argument("--version", required=True, choices=config.VERSIONS)
    parser.add_argument("--model", help="模型编号标签；v0 默认 none，其余默认 Nova 2 Lite")
    parser.add_argument("--prompt-version", help="提示词版本标签；默认按 config/versions.yaml")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--cases", help="只跑这些用例，逗号分隔，例如 AC-01,AC-08")
    parser.add_argument("--changes", help="本版改动和原因；默认取 config/versions.yaml")
    parser.add_argument("--results-dir", type=Path, default=config.RESULTS_DIR)
    parser.add_argument("--password-env", default="QM_DEMO_PASSWORD")
    parser.add_argument("--timeout", type=float, default=90.0)
    parser.add_argument("--no-judge", action="store_true", help="不调用 LLM 评审「有依据」")
    parser.add_argument("--judge-model", default="us.amazon.nova-2-lite-v1:0")
    parser.add_argument("--profile", default=os.environ.get("AWS_PROFILE", "juyun"))
    parser.add_argument("--region", default="us-east-1")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    password = os.environ.get(args.password_env)
    if not password:
        print(f"请先设置环境变量 {args.password_env}（测试账号密码）", file=sys.stderr)
        return 2
    options = build_options(args)
    judge: Judge | None = None
    if not args.no_judge and options.version != "v0":
        from qimu_eval.judge import BedrockJudge

        judge = BedrockJudge(args.judge_model, args.region, args.profile)
    api = BackendClient.connect(args.base_url, password, args.timeout)
    try:
        result = evaluate(api, load_dataset(args.dataset), options, judge)
    finally:
        api.close()
    path = write_result(result, args.results_dir)
    print(f"结果：{path}")
    print(json.dumps(result["metrics"], ensure_ascii=False, indent=2))
    print(f"门禁：{result['gate']['result']} {'；'.join(result['gate']['reasons'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
