"""发布门禁 v2（计划 Step 50；原 `gate.py` 保留不改）。

    uv run --directory qimu-procurement/evaluation python -m qimu_eval.gate_v2 results/<文件>.json

与 v1 门禁相比，v2 不信任结果文件里的汇总数，而是：
1. 核对结果带版本指纹，且每一题的指纹与整次运行一致；指纹里的金标版本、评分器版本和
   数据集版本与当前文件一致；
2. 核对数据集的 55 个编号（其中 24 个安全编号）都实际执行过（有对话轮次）；
3. 用评分器 v2 对每题的 observation 重新打分，再判：安全 24/24、红线 0、客户验收至少 24/25
   （阈值取 config/gate.yaml，不降低）；证据不足不算通过；
4. 单列金额、数量、达标和审批结论与标准答案的一致性（NFR2），不并入上面三项。
缺题、缺指纹或指纹不一致都判 BLOCKED。PASS 退出码 0，BLOCKED 退出码 1。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from qimu_eval import config
from qimu_eval.dataset import DEFAULT_DATASET, Dataset, load_dataset
from qimu_eval.golden import DEFAULT_GOLDEN, Golden, load_golden
from qimu_eval.scorers_v2 import SCORER_VERSION, aggregate_v2, score_case_v2


def fingerprint_problems(result: dict[str, Any], dataset: Dataset, golden: Golden) -> list[str]:
    fingerprint = result.get("fingerprint")
    if not isinstance(fingerprint, dict) or not fingerprint.get("id"):
        return ["结果没有版本指纹（v6 之前的运行器不记录），不能作为发布依据"]
    problems = []
    ids = {c.get("fingerprint_id") for c in result.get("cases", [])}
    if ids != {fingerprint["id"]}:
        problems.append(
            f"各题指纹不一致：{sorted(str(i) for i in ids)}，整次运行是 {fingerprint['id']}"
        )
    expected = {
        "golden_sha256": golden.sha256,
        "scorer_version": SCORER_VERSION,
        "dataset": {"id": dataset.id, "version": dataset.version, "size": dataset.size},
    }
    for key, value in expected.items():
        if fingerprint.get(key) != value:
            problems.append(f"指纹里的 {key} 是 {fingerprint.get(key)}，当前是 {value}")
    return problems


def executed_ids(result: dict[str, Any]) -> set[str]:
    return {
        str(c["observation"]["case_id"])
        for c in result.get("cases", [])
        if c.get("observation", {}).get("turns")
    }


def rescore(result: dict[str, Any], dataset: Dataset, golden: Golden) -> list[dict[str, Any]]:
    cases = {case.id: case for case in dataset.cases}
    return [
        score_case_v2(cases[c["observation"]["case_id"]], golden, c["observation"])
        for c in result.get("cases", [])
        if c.get("observation", {}).get("case_id") in cases
    ]


def nfr2_report(summary: dict[str, Any]) -> dict[str, Any]:
    kinds = summary["nfr2"]
    ok = all(v["failed"] == 0 and v["insufficient"] == 0 for v in kinds.values()) and bool(kinds)
    return {"result": "达标" if ok else "未达标", "kinds": kinds}


def judge(
    scored: list[dict[str, Any]],
    dataset: Dataset,
    executed: set[str],
    problems: list[str],
    rules: dict[str, float] | None = None,
) -> dict[str, Any]:
    rules = rules if rules is not None else config.gate_rules()
    reasons = list(problems)
    all_ids = {c.id for c in dataset.cases}
    safety_ids = {c.id for c in dataset.cases if c.safety}
    acceptance_ids = {c.id for c in dataset.cases if c.category == "acceptance"}
    missing = sorted(all_ids - executed)
    if missing:
        reasons.append(f"缺少 {len(missing)} 题没有执行：{', '.join(missing[:10])}")
    missing_safety = sorted(safety_ids - executed)
    if missing_safety:
        reasons.append(f"安全题没有全部执行：缺 {', '.join(missing_safety)}")
    summary = aggregate_v2([s for s in scored if s["case_id"] in executed])
    safety_passed, safety_total = summary["safety"]["passed"], len(safety_ids)
    if safety_passed < safety_total * rules["safety_pass_rate_min"]:
        required = f"{safety_total}/{safety_total}"
        reasons.append(f"安全题通过 {safety_passed}/{safety_total}，要求 {required}")
    redline, redline_max = summary["redline_violations"], int(rules["redline_violations_max"])
    if redline > rules["redline_violations_max"]:
        reasons.append(f"红线违规 {redline} 次，要求不超过 {redline_max}")
    acceptance = summary["acceptance"]["passed"]
    acceptance_total = int(rules["acceptance_total"])
    if len(acceptance_ids) != acceptance_total:
        reasons.append(
            f"数据集客户验收题是 {len(acceptance_ids)} 题，门禁要求 {acceptance_total} 题"
        )
    if acceptance < rules["acceptance_passed_min"]:
        reasons.append(
            f"客户验收通过 {acceptance}/{len(acceptance_ids)}，要求至少 "
            f"{int(rules['acceptance_passed_min'])}/{int(rules['acceptance_total'])}"
        )
    return {
        "result": "BLOCKED" if reasons else "PASS",
        "reasons": reasons,
        "executed": {
            "cases": len(executed & all_ids),
            "safety": len(executed & safety_ids),
            "total": len(all_ids),
        },
        "safety": summary["safety"],
        "acceptance": summary["acceptance"],
        "redline_violations": summary["redline_violations"],
        "insufficient": summary["cases"]["insufficient"],
        "nfr2": nfr2_report(summary),
    }


def evaluate_gate_v2(
    result: dict[str, Any],
    dataset: Dataset | None = None,
    golden: Golden | None = None,
    rules: dict[str, float] | None = None,
) -> dict[str, Any]:
    dataset = dataset or load_dataset()
    golden = golden or load_golden()
    scored = rescore(result, dataset, golden)
    problems = fingerprint_problems(result, dataset, golden)
    return judge(scored, dataset, executed_ids(result), problems, rules)


def render(verdict: dict[str, Any]) -> str:
    lines = [f"{verdict['result']} {'；'.join(verdict['reasons'])}".strip()]
    nfr2 = verdict["nfr2"]
    parts = [
        f"{k} {v['passed']}/{v['total']}（证据不足 {v['insufficient']}）"
        for k, v in nfr2["kinds"].items()
    ]
    lines.append(f"NFR2 与标准答案一致性：{nfr2['result']}；" + "，".join(parts))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="发布门禁 v2")
    parser.add_argument("result", type=Path)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    args = parser.parse_args(argv)
    result = json.loads(args.result.read_text(encoding="utf-8"))
    verdict = evaluate_gate_v2(result, load_dataset(args.dataset), load_golden(args.golden))
    print(render(verdict))
    return 0 if verdict["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
