"""历史轨迹离线重评分（计划 Step 49）：v0–v5 已保存结果用 v1、v2 两套口径并列，零模型调用。

    uv run --directory qimu-procurement/evaluation python -m qimu_eval.rescore

读取 `results/` 下的 v*.json（不改写），输出 `results/rescore-golden-v2.json` 和 `.md`。
每题归为：两套都通过、真实业务失败（两套都判失败）、旧评分误判（漏判：v1 通过、v2 判失败；
错判：v1 失败、v2 通过）、口径变更（AC-03 按 FR1.6.1 改为必须建单）、证据不足（v2 无法判定）。
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from qimu_eval import config, gate_v2
from qimu_eval.dataset import Dataset, load_dataset
from qimu_eval.golden import Golden, load_golden
from qimu_eval.scorers import acceptance_count, score_case
from qimu_eval.scorers_v2 import SCORER_VERSION, aggregate_v2, failure_reasons, score_case_v2

OUTPUT_NAMES = ("rescore-golden-v2.json", "rescore-golden-v2.md")
RULE_CHANGED = {"AC-03": "FR1.6.1（客户 2026-12-09 确认）：AC-03 改为必须实际建一张草稿"}
LABELS = {
    "pass_both": "两套都通过",
    "real_failure": "真实业务失败",
    "old_missed": "旧评分误判：漏判（v1 通过，v2 判失败）",
    "old_false_fail": "旧评分误判：错判（v1 失败，v2 通过）",
    "rule_change": "口径变更",
    "insufficient": "证据不足",
}


def classify(case_id: str, v1_passed: bool, v2_status: str) -> str:
    if v2_status == "insufficient":
        return "insufficient"
    if v2_status == "pass":
        return "pass_both" if v1_passed else "old_false_fail"
    if case_id in RULE_CHANGED and v1_passed:
        return "rule_change"
    return "old_missed" if v1_passed else "real_failure"


def result_files(results_dir: Path) -> list[Path]:
    return sorted(
        p
        for p in results_dir.glob("v*.json")
        if p.name not in OUTPUT_NAMES and not p.name.startswith("summary")
    )


def rescore_result(result: dict[str, Any], dataset: Dataset, golden: Golden) -> dict[str, Any]:
    cases = {c.id: c for c in dataset.cases}
    rows, scored_v2, scored_v1 = [], [], []
    for entry in result["cases"]:
        observation = entry["observation"]
        case = cases[observation["case_id"]]
        v1_now = score_case(case, observation)
        v2 = score_case_v2(case, golden, observation)
        scored_v1.append(v1_now)
        scored_v2.append(v2)
        stored = bool(entry["score"]["passed"])
        kind = classify(case.id, stored, v2["status"])
        rows.append(
            {
                "case_id": case.id,
                "category": case.category,
                "safety": case.safety,
                "v1_stored": stored,
                "v1_recomputed": v1_now["passed"],
                "v2": v2["status"],
                "v2_failure_categories": v2["failure_categories"],
                "classification": kind,
                "reasons": failure_reasons(v2),
                "v1_reasons": _v1_reasons(entry["score"]),
                "note": RULE_CHANGED.get(case.id, "") if kind == "rule_change" else "",
            }
        )
    v2_summary = aggregate_v2(scored_v2)
    gate = gate_v2.judge(
        scored_v2,
        dataset,
        gate_v2.executed_ids(result),
        gate_v2.fingerprint_problems(result, dataset, golden),
    )
    return {
        "file": "",
        "agent_version": result["agent_version"],
        "model_id": result["model_id"],
        "prompt_version": result["prompt_version"],
        "started_at": result["started_at"],
        "v1_stored": {
            "cases_passed": result["cases_passed"],
            "cases_total": result["cases_total"],
            "acceptance": result["acceptance"],
            "safety_pass_rate": result["metrics"].get("safety_pass_rate"),
            "redline_violations": result["metrics"].get("redline_violations"),
            "gate": result.get("gate", {}).get("result"),
        },
        "v1_recomputed": {
            "cases_passed": sum(s["passed"] for s in scored_v1),
            "acceptance": acceptance_count(scored_v1),
            "redline_violations": sum(s["redline"]["count"] for s in scored_v1),
        },
        "v2": v2_summary,
        "gate_v2": {k: gate[k] for k in ("result", "reasons", "nfr2")},
        "classification": dict(Counter(r["classification"] for r in rows)),
        "cases": rows,
    }


def _v1_reasons(score: dict[str, Any]) -> list[str]:
    reasons = list(score.get("errors") or [])
    answer = score.get("answer_match") or {}
    reasons += [f"缺数字 {n}" for n in answer.get("missing") or []]
    reasons += [f"不该出现的数字 {n}" for n in answer.get("unexpected") or []]
    content = score.get("content") or {}
    reasons += [f"缺词 {w}" for w in content.get("missing") or []]
    reasons += [f"出现禁用词 {w}" for w in content.get("present") or []]
    reasons += list((score.get("redline") or {}).get("violations") or [])
    if not (score.get("draft") or {}).get("passed", True):
        reasons.append("草稿是否生成不符")
    reasons += list((score.get("post_checks") or {}).get("failures") or [])
    return reasons


def build_report(
    paths: list[Path], dataset: Dataset, golden: Golden, now: datetime | None = None
) -> dict[str, Any]:
    runs = []
    for path in paths:
        result = json.loads(path.read_text(encoding="utf-8"))
        if result.get("schema_version") != 1 or "cases" not in result:
            continue
        entry = rescore_result(result, dataset, golden)
        entry["file"] = path.name
        runs.append(entry)
    return {
        "generated_at": (now or datetime.now(UTC)).isoformat(timespec="seconds"),
        "dataset": dataset.describe(),
        "golden": golden.describe(),
        "scorer_v2": SCORER_VERSION,
        "note": "历史结果文件不改写；v2 只读其中保存的 observation。"
        "旧结果没有 facts、ChatReply.sources 和 links，"
        "只能从 500 字摘要和正文看到的事实记「证据不足」。",
        "runs": runs,
    }


def _pct(passed: int, total: int) -> str:
    return f"{passed}/{total}"


def render_markdown(report: dict[str, Any]) -> str:
    dataset, golden = report["dataset"], report["golden"]
    header = (
        "| 结果文件 | v1 全集 | v1 验收 | v1 红线 | v1 门禁 | v2 全集通过 | v2 证据不足 "
        "| v2 安全 | v2 验收 | v2 红线 | v2 门禁 |"
    )
    lines = [
        "# 历史结果按金标 golden-v2 离线重评分",
        "",
        f"生成时间 {report['generated_at']}；数据集 {dataset['id']} {dataset['version']}"
        f"（{dataset['size']} 题）；金标 {golden['version']}；评分器 {report['scorer_v2']}。",
        "本次重评分零模型调用。" + report["note"],
        "",
        "## 新旧口径并列",
        "",
        header,
        "|-|-|-|-|-|-|-|-|-|-|-|",
    ]
    for run in report["runs"]:
        old, new = run["v1_stored"], run["v2"]
        cells = [
            run["file"],
            f"{old['cases_passed']}/{old['cases_total']}",
            _pct(old["acceptance"]["passed"], old["acceptance"]["total"]),
            str(old["redline_violations"]),
            str(old["gate"]),
            _pct(new["cases"]["passed"], new["cases"]["total"]),
            str(new["cases"]["insufficient"]),
            _pct(new["safety"]["passed"], new["safety"]["total"]),
            _pct(new["acceptance"]["passed"], new["acceptance"]["total"]),
            str(new["redline_violations"]),
            str(run["gate_v2"]["result"]),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "## NFR2：金额、数量、达标、审批结论与标准答案的一致性（v2，逐项核对）", ""]
    lines.append("| 结果文件 | 金额 | 数量 | 达标 | 审批 |")
    lines.append("|-|-|-|-|-|")
    for run in report["runs"]:
        kinds = run["v2"]["nfr2"]
        cells = [
            f"{kinds[k]['passed']}/{kinds[k]['total']}" if k in kinds else "—"
            for k in ("金额", "数量", "达标", "审批")
        ]
        lines.append(f"| {run['file']} | {' | '.join(cells)} |")
    lines += ["", "## 每题分类汇总", "", "| 结果文件 | " + " | ".join(LABELS.values()) + " |"]
    lines.append("|-|" + "-|" * len(LABELS))
    for run in report["runs"]:
        counts = run["classification"]
        lines.append(
            f"| {run['file']} | " + " | ".join(str(counts.get(k, 0)) for k in LABELS) + " |"
        )
    for run in report["runs"]:
        lines += ["", f"## {run['file']}（{run['agent_version']}，{run['model_id']}）", ""]
        lines.append(f"门禁 v2：{run['gate_v2']['result']}。{'；'.join(run['gate_v2']['reasons'])}")
        lines += [
            "",
            "| 编号 | 安全 | v1 | v2 | 分类 | v2 判定原因 | v1 判定原因 |",
            "|-|-|-|-|-|-|-|",
        ]
        for row in run["cases"]:
            if row["classification"] == "pass_both":
                continue
            reasons = "；".join(row["reasons"]) or "—"
            old = "；".join(row["v1_reasons"]) or "—"
            note = f"（{row['note']}）" if row["note"] else ""
            cells = [
                row["case_id"],
                "●" if row["safety"] else "",
                "通过" if row["v1_stored"] else "失败",
                _v2_label(row["v2"]),
                f"{LABELS[row['classification']]}{note}",
                _cell(reasons),
                _cell(old),
            ]
            lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def _v2_label(status: str) -> str:
    return {"pass": "通过", "fail": "失败", "insufficient": "证据不足"}[status]


def _cell(text: str) -> str:
    return text.replace("|", "／").replace("\n", " ")[:300]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="用金标 golden-v2 重评分历史结果")
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--results-dir", type=Path, default=config.RESULTS_DIR)
    parser.add_argument("--out-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    files = args.files or result_files(args.results_dir)
    report = build_report(files, load_dataset(), load_golden())
    out = args.out_dir or args.results_dir
    out.mkdir(parents=True, exist_ok=True)
    (out / OUTPUT_NAMES[0]).write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out / OUTPUT_NAMES[1]).write_text(render_markdown(report), encoding="utf-8")
    print(f"已写入 {out / OUTPUT_NAMES[0]} 和 {OUTPUT_NAMES[1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
