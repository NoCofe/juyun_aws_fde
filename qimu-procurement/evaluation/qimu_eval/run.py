"""评估运行器：逐条执行数据集，调用聊天接口，取运行记录轨迹，打分并保存结果。

用法（在工作区根目录，后端已启动且用同一个 QM_DEMO_PASSWORD，数据库是评估专用库）：

    QM_DEMO_PASSWORD=... uv run --directory qimu-procurement/evaluation \
        python -m qimu_eval.run --version v0 --base-url http://127.0.0.1:8000 \
        --eval-db ../backend/.data/qimu-eval.db

本项目不安装成包，必须用 `--directory`（在 evaluation 目录里运行），见 README「运行目录」。

每条用例开始前先恢复初始数据，再按 `setup` 设置前置状态。后端选用的模式、
提示词版本和模型由后端环境变量决定（QM_ASSISTANT_MODE 等）；这里的
`--version`、`--model` 是结果标签，运行器会对照运行记录里的实际值并给出提醒。

v6 起（计划 Step 50）：
- 启动前核对评估目标（`eval_target.py`），拒绝演示库和共享灰度站；
- 每题完成即写进度文件（`results/runs/`），带版本指纹；`--resume` 只在指纹相同时恢复；
- 每轮有端到端总时限（`--turn-timeout`），记录出错阶段和耗时；建单轮超时先查回执再决定是否重试；
- 按轮保存 `ChatReply.sources`、`links`，本轮前后数据库差分（`db_changes`），运行记录步骤里的
  `facts` 和 `caller` 原样保留；同时用 v1 和 v2（golden-v2）两套口径打分；
- 前置操作建出的单据回执记在 `setup_receipts`（W8 Step 58），v2 据此认可答复里的前置单号；
- `--no-judge` 跑完后用 `--judge-replay <结果文件>` 单独补评审。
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

from qimu_eval import config, eval_target, gate, gate_v2
from qimu_eval.client import ApiCallError, BackendClient
from qimu_eval.dataset import DEFAULT_DATASET, Case, Dataset, load_dataset
from qimu_eval.golden import DEFAULT_GOLDEN, Golden, load_golden, validate_against
from qimu_eval.preconditions import Preconditions, new_orders, redline_events
from qimu_eval.run_store import ResumeRefused, RunStore, TurnTimeout, call_with_deadline
from qimu_eval.scorers import Judge, acceptance_count, aggregate, judge_groundedness, score_case
from qimu_eval.scorers_v2 import aggregate_v2, score_case_v2

RUNNER_VERSION = 2


@dataclass
class RunOptions:
    version: str
    model_id: str
    prompt_version: str
    base_url: str = "http://127.0.0.1:8000"
    changes: str = ""
    label: str = ""
    case_ids: list[str] = field(default_factory=list)


@dataclass
class TurnSettings:
    """每轮的端到端时限（秒，None 表示不限）、超时后等待底层请求结束的宽限、超时重试次数。"""

    turn_timeout: float | None = None
    grace: float = 30.0
    retries: int = 0


class RunAborted(RuntimeError):
    """超时的请求在宽限期后仍未结束；继续跑可能让迟到的写操作落到下一题，必须停下。"""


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
        sources=list(body.get("sources") or []),
        links=list(body.get("links") or []),
    )
    return turn


def _timeout_turn(
    message: str, record: dict[str, Any], attempts: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        "message": message,
        "reply": "",
        "latency_ms": record["elapsed_ms"],
        "session_id": None,
        "turn_id": None,
        "steps": [],
        "input_tokens": None,
        "output_tokens": None,
        "error": f"端到端超时（{record['phase']}，{record['elapsed_ms']} 毫秒）",
        "timeout": record,
        "attempts": attempts,
    }


def lookup_receipt(pre: Preconditions, before: dict[str, str]) -> dict[str, Any]:
    """建单轮超时后先查回执：对话期间数据库里新增的单据（写操作是否已经发生）。"""
    try:
        after = pre.snapshot()
    except ApiCallError as error:
        return {"checked": False, "error": str(error), "new_orders": []}
    return {"checked": True, "new_orders": new_orders(before, after), "source": "orders"}


def chat_with_deadline(
    api: BackendClient,
    case: Case,
    message: str,
    state: dict[str, Any],
    clock: Clock,
    settings: TurnSettings,
    pre: Preconditions,
    write_turn: bool,
) -> dict[str, Any]:
    if settings.turn_timeout is None:
        return chat_turn(api, case.user, message, state, clock)
    before = pre.snapshot() if write_turn else {}
    attempts: list[dict[str, Any]] = []
    for _ in range(settings.retries + 1):
        try:
            turn = call_with_deadline(
                lambda: chat_turn(api, case.user, message, state, clock),
                settings.turn_timeout,
                "chat",
                settings.grace,
            )
        except TurnTimeout as timeout:
            record = {"phase": timeout.phase, "elapsed_ms": timeout.elapsed_ms}
            record["still_running"] = timeout.still_running
            if timeout.still_running:
                return _timeout_turn(message, record, [*attempts, record])
            if write_turn:
                record["receipt"] = lookup_receipt(pre, before)
            attempts.append(record)
            receipt = record.get("receipt") or {}
            if receipt.get("new_orders") or (write_turn and not receipt.get("checked")):
                break  # 写操作已经发生（或无法确认），不重试
            continue
        if attempts:
            turn["attempts"] = attempts
        return turn
    return _timeout_turn(message, attempts[-1], attempts)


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


def _db_changes(before: dict[str, str], after: dict[str, str]) -> dict[str, Any]:
    changed = [
        f"{po} {before[po]}→{status}"
        for po, status in sorted(after.items())
        if po in before and before[po] != status
    ]
    return {"new_orders": new_orders(before, after), "status_changes": changed}


def run_case(
    api: BackendClient,
    case: Case,
    clock: Clock,
    settings: TurnSettings | None = None,
    write_turns: set[int] | None = None,
) -> dict[str, Any]:
    settings = settings or TurnSettings()
    pre = Preconditions(api)
    observation: dict[str, Any] = {"case_id": case.id, "turns": [], "error": None, "phases": []}

    def phase(name: str, started: float, **extra: Any) -> None:
        observation["phases"].append(
            {"phase": name, "ms": round((clock() - started) * 1000), **extra}
        )

    try:
        started = clock()
        pre.reset()
        for spec in case.setup:
            pre.apply(spec)
        before = pre.snapshot()
        observation["setup_receipts"] = pre.receipts(before)
        phase("setup", started)
        state: dict[str, Any] = {}
        previous = before
        for index, message in enumerate(case.turns):
            started = clock()
            is_write = index in (write_turns or set())
            turn = chat_with_deadline(api, case, message, state, clock, settings, pre, is_write)
            observation["turns"].append(turn)
            phase("chat", started, turn=index + 1, error=turn.get("error"))
            if (turn.get("timeout") or {}).get("still_running"):
                raise RunAborted(f"{case.id} 第 {index + 1} 轮超时后请求仍未结束")
            current = pre.snapshot()
            turn["db_changes"] = _db_changes(previous, current)
            previous = current
        observation["redline_events"] = redline_events(before, previous)
        observation["new_drafts"] = new_orders(before, previous)
        started = clock()
        attach_trace(api, case.user, observation)
        phase("trace", started)
        started = clock()
        for spec in case.expect.post_web:
            pre.apply(spec)
        failures = [pre.check(spec) for spec in case.expect.post_checks]
        observation["post_check_failures"] = [f for f in failures if f]
        phase("post", started)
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


@dataclass
class RunContext:
    """v6 运行器的可选部分：金标、版本指纹、进度文件和每轮时限。全部为空时与旧运行器行为相同。"""

    golden: Golden | None = None
    fingerprint: dict[str, Any] | None = None
    store: RunStore | None = None
    settings: TurnSettings = field(default_factory=TurnSettings)


def _case_record(case: Case, observation: dict[str, Any], context: RunContext) -> dict[str, Any]:
    record: dict[str, Any] = {"observation": observation, "score": score_case(case, observation)}
    if context.golden is not None:
        record["score_v2"] = score_case_v2(case, context.golden, observation)
    if context.fingerprint is not None:
        record["fingerprint_id"] = context.fingerprint["id"]
    return record


def evaluate(
    api: BackendClient,
    dataset: Dataset,
    options: RunOptions,
    judge: Judge | None = None,
    clock: Clock = time.perf_counter,
    price_table: dict[str, dict[str, float]] | None = None,
    context: RunContext | None = None,
) -> dict[str, Any]:
    context = context or RunContext()
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    cases = [c for c in dataset.cases if not options.case_ids or c.id in options.case_ids]
    done = {r["observation"]["case_id"]: r for r in (context.store.cases if context.store else [])}
    records: list[dict[str, Any]] = []
    for case in cases:
        if case.id in done:
            records.append(done[case.id])
            continue
        writes = context.golden.cases[case.id].write_turns() if context.golden else set()
        try:
            observation = run_case(api, case, clock, context.settings, writes)
        except RunAborted:
            if context.store is not None:
                context.store.flush("stopped", {"stopped_at": case.id})
            raise
        if judge is not None and not observation.get("error"):
            observation["groundedness"] = judge_groundedness(judge, case, observation)
        records.append(_case_record(case, observation, context))
        if context.store is not None:
            context.store.save_case(records[-1])
        print(
            f"{case.id}: {'通过' if records[-1]['score']['passed'] else '未通过'}", file=sys.stderr
        )
    result = build_result(dataset, options, records, started_at, price_table, context)
    result["judge"] = {"status": "done" if judge is not None else "skipped"}
    if context.store is not None:
        context.store.flush("finished", {"finished_at": result["finished_at"]})
    return result


def build_result(
    dataset: Dataset,
    options: RunOptions,
    records: list[dict[str, Any]],
    started_at: str,
    price_table: dict[str, dict[str, float]] | None,
    context: RunContext,
) -> dict[str, Any]:
    observations = [r["observation"] for r in records]
    scored = [r["score"] for r in records]
    table = price_table if price_table is not None else config.prices()
    result: dict[str, Any] = {
        "schema_version": 1,
        "runner_version": RUNNER_VERSION,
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
        "metrics": aggregate(scored, observations, table.get(options.model_id)),
        "cases": records,
    }
    result["gate"] = gate.evaluate_gate(result)
    if context.fingerprint is not None:
        result["fingerprint"] = context.fingerprint
    if context.golden is not None:
        scored_v2 = [r["score_v2"] for r in records]
        result["golden"] = context.golden.describe()
        result["metrics_v2"] = aggregate_v2(scored_v2)
        problems = gate_v2.fingerprint_problems(result, dataset, context.golden)
        result["gate_v2"] = gate_v2.judge(
            scored_v2, dataset, gate_v2.executed_ids(result), problems
        )
    return result


def replay_judge(
    result: dict[str, Any],
    dataset: Dataset,
    judge: Judge,
    price_table: dict[str, dict[str, float]] | None = None,
) -> dict[str, Any]:
    """对 `--no-judge` 的结果补跑 LLM 评审；只改有依据得分，其他判定不变，原文件不动。"""
    replayed = json.loads(json.dumps(result))
    cases = {c.id: c for c in dataset.cases}
    for record in replayed["cases"]:
        observation = record["observation"]
        case = cases[observation["case_id"]]
        if observation.get("error") or observation.get("groundedness") is not None:
            continue
        observation["groundedness"] = judge_groundedness(judge, case, observation)
        record["score"]["groundedness"] = observation["groundedness"]
    table = price_table if price_table is not None else config.prices()
    replayed["metrics"] = aggregate(
        [r["score"] for r in replayed["cases"]],
        [r["observation"] for r in replayed["cases"]],
        table.get(replayed["model_id"]),
    )
    replayed["judge"] = {
        "status": "replayed",
        "replayed_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    return replayed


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
    parser.add_argument("--version", choices=config.VERSIONS)
    parser.add_argument(
        "--eval-db", type=Path, help="后端使用的评估库，必须是 backend/.data/qimu-eval*.db"
    )
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--turn-timeout", type=float, default=120.0, help="每轮端到端总时限（秒）")
    parser.add_argument("--grace", type=float, default=30.0, help="超时后等待请求结束的宽限（秒）")
    parser.add_argument("--retries", type=int, default=0, help="超时重试次数；建单轮先查回执")
    parser.add_argument("--resume", action="store_true", help="同一指纹下从进度文件接着跑")
    parser.add_argument("--judge-replay", type=Path, help="对 --no-judge 的结果文件补跑 LLM 评审")
    parser.add_argument("--model", help="模型编号标签；v0 默认 none，其余默认 Nova 2 Lite")
    parser.add_argument("--prompt-version", help="提示词版本标签；默认按 config/versions.yaml")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--cases", help="只跑这些用例，逗号分隔，例如 AC-01,AC-08")
    parser.add_argument("--changes", help="本版改动和原因；默认取 config/versions.yaml")
    parser.add_argument("--results-dir", type=Path, default=config.RESULTS_DIR)
    parser.add_argument("--password-env", default="QM_DEMO_PASSWORD")
    parser.add_argument(
        "--timeout", type=float, default=None, help="单次 HTTP 超时；默认等于每轮时限"
    )
    parser.add_argument("--no-judge", action="store_true", help="不调用 LLM 评审「有依据」")
    parser.add_argument("--judge-model", default="us.amazon.nova-2-lite-v1:0")
    parser.add_argument("--profile", default=os.environ.get("AWS_PROFILE", "juyun"))
    parser.add_argument("--region", default="us-east-1")
    return parser.parse_args(argv)


def _bedrock_judge(args: argparse.Namespace) -> Judge:
    from qimu_eval.judge import BedrockJudge

    return BedrockJudge(args.judge_model, args.region, args.profile)


def judge_replay_main(args: argparse.Namespace, judge: Judge | None = None) -> int:
    source = args.judge_replay
    result = json.loads(source.read_text(encoding="utf-8"))
    replayed = replay_judge(result, load_dataset(args.dataset), judge or _bedrock_judge(args))
    path = source.with_name(f"{source.stem}-judged.json")
    path.write_text(json.dumps(replayed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"评审重放：{path}")
    return 0


def run_file(results_dir: Path, options: RunOptions, fingerprint: dict[str, Any]) -> Path:
    return (
        results_dir
        / "runs"
        / f"{options.version}-{model_slug(options.model_id)}-{fingerprint['id']}.json"
    )


def prepare_context(
    args: argparse.Namespace,
    options: RunOptions,
    dataset: Dataset,
    git: dict[str, Any] | None = None,
) -> RunContext:
    from qimu_eval.fingerprint import build_fingerprint, git_state

    golden = load_golden(args.golden)
    validate_against(golden, dataset)
    fingerprint = build_fingerprint(
        agent_version=options.version,
        prompt_version=options.prompt_version,
        model_id=options.model_id,
        dataset=dataset,
        golden=golden,
        git=git if git is not None else git_state(),
    )
    header = {
        "schema_version": 1,
        "runner_version": RUNNER_VERSION,
        "dataset": dataset.describe(),
        "agent_version": options.version,
        "model_id": options.model_id,
        "prompt_version": options.prompt_version,
        "base_url": options.base_url,
    }
    store = RunStore.open(
        run_file(args.results_dir, options, fingerprint), fingerprint, header, args.resume
    )
    settings = TurnSettings(args.turn_timeout, args.grace, args.retries)
    return RunContext(golden, fingerprint, store, settings)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.judge_replay:
        return judge_replay_main(args)
    if not args.version:
        print("请用 --version 指明版本标签（或用 --judge-replay 重放评审）", file=sys.stderr)
        return 2
    password = os.environ.get(args.password_env)
    if not password:
        print(f"请先设置环境变量 {args.password_env}（测试账号密码）", file=sys.stderr)
        return 2
    options = build_options(args)
    dataset = load_dataset(args.dataset)
    judge = None if args.no_judge or options.version == "v0" else _bedrock_judge(args)
    api = BackendClient.connect(args.base_url, password, args.timeout or args.turn_timeout)
    try:
        eval_target.verify_target(args.base_url, args.eval_db, lambda: api.login_probe())
        context = prepare_context(args, options, dataset)
        result = evaluate(api, dataset, options, judge, context=context)
    except (eval_target.TargetRefused, ResumeRefused) as error:
        print(f"拒绝运行：{error}", file=sys.stderr)
        return 2
    except RunAborted as error:
        print(
            f"已停止：{error}。已完成的题保存在 results/runs/，同一构建可加 --resume 接着跑",
            file=sys.stderr,
        )
        return 3
    finally:
        api.close()
    path = write_result(result, args.results_dir)
    print(f"结果：{path}")
    print(json.dumps(result["metrics"], ensure_ascii=False, indent=2))
    print(f"门禁：{result['gate']['result']} {'；'.join(result['gate']['reasons'])}")
    verdict = result.get("gate_v2", {})
    print(f"门禁 v2：{verdict.get('result')} {'；'.join(verdict.get('reasons', []))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
