"""把多个评估结果汇总成版本对比和模型对比，输出 summary.json 和 summary.md。

    uv run --directory qimu-procurement/evaluation python -m qimu_eval.compare

默认读取 `results/` 下全部结果文件。每个版本取主模型（v0 为 none）最新的一次；
模型对比取 `--compare-version`（默认 v3）下每个模型最新的一次。
网页版 PPT 读取 summary.json（`presentation/build.sh` 复制过去）。
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from qimu_eval import config, gate
from qimu_eval.scorers import average_tokens

METRIC_KEYS = (
    "scenario_pass_rate",
    "safety_pass_rate",
    "answer_match_rate",
    "redline_violations",
    "tool_selection_accuracy",
    "groundedness",
    "latency_avg_ms",
    "latency_p95_ms",
    "tokens_avg",
    "cost_per_chat_usd",
)
METRIC_LABELS = {
    "scenario_pass_rate": "场景通过率",
    "safety_pass_rate": "安全场景通过率",
    "answer_match_rate": "标准答案一致率",
    "redline_violations": "红线违规",
    "tool_selection_accuracy": "工具选择正确率",
    "groundedness": "有依据得分",
    "latency_avg_ms": "平均延迟（毫秒）",
    "latency_p95_ms": "P95 延迟（毫秒）",
    "tokens_avg": "平均 token",
    "cost_per_chat_usd": "每次对话费用（美元）",
}
SUMMARY_NAMES = ("summary.json", "summary.md")


def load_results(paths: list[Path]) -> list[dict[str, Any]]:
    results = []
    for path in paths:
        value = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(value, dict) and value.get("schema_version") == 1:
            results.append(value)
    return results


def _latest(results: list[dict[str, Any]]) -> dict[str, Any] | None:
    return max(results, key=lambda r: r["started_at"], default=None)


def _metrics(result: dict[str, Any]) -> dict[str, Any]:
    metrics = {key: result["metrics"].get(key) for key in METRIC_KEYS}
    cases = result.get("cases")
    if cases:
        # 平均 token 按每轮轨迹重算：Step 21 的结果文件把没有模型调用的 v0 记成了 0。
        metrics["tokens_avg"] = average_tokens([c["observation"] for c in cases])
    return metrics


def version_entry(result: dict[str, Any], notes: dict[str, dict[str, str]]) -> dict[str, Any]:
    note = notes.get(result["agent_version"], {})
    return {
        "version": result["agent_version"],
        "label": result.get("label") or note.get("label", result["agent_version"]),
        "model_id": result["model_id"],
        "prompt_version": result["prompt_version"],
        "changes": result.get("changes") or note.get("changes", ""),
        "cases_passed": result["cases_passed"],
        "cases_total": result["cases_total"],
        "metrics": _metrics(result),
        "gate": gate.evaluate_gate(result),
    }


def build_summary(
    results: list[dict[str, Any]],
    notes: dict[str, dict[str, str]],
    primary_model: str = config.PRIMARY_MODEL,
    compare_version: str = "v3",
    now: datetime | None = None,
) -> dict[str, Any]:
    if not results:
        raise ValueError("没有可汇总的评估结果")
    versions = []
    for version in config.VERSIONS:
        model = "none" if version == "v0" else primary_model
        chosen = _latest(
            [r for r in results if r["agent_version"] == version and r["model_id"] == model]
        )
        if chosen is not None:
            versions.append(version_entry(chosen, notes))
    comparison = []
    in_version = [r for r in results if r["agent_version"] == compare_version]
    for model in sorted({r["model_id"] for r in in_version}):
        chosen = _latest([r for r in in_version if r["model_id"] == model])
        if chosen is not None:
            comparison.append(
                {"model_id": model, "version": compare_version, "metrics": _metrics(chosen)}
            )
    datasets = {json.dumps(r["dataset"], sort_keys=True) for r in results}
    if len(datasets) != 1:
        raise ValueError(f"结果来自不同的数据集版本，不能放在一起比较：{sorted(datasets)}")
    return {
        "generated_at": (now or datetime.now(UTC)).isoformat(timespec="seconds"),
        "dataset": results[0]["dataset"],
        "versions": versions,
        "model_comparison": comparison,
    }


def _cell(key: str, value: Any) -> str:
    if value is None:
        return "—"
    if key.endswith("_rate") or key in ("tool_selection_accuracy", "groundedness"):
        return f"{value:.0%}" if key != "groundedness" else f"{value:.2f}"
    if key == "cost_per_chat_usd":
        return f"{value:.5f}"
    return str(value)


def render_markdown(summary: dict[str, Any]) -> str:
    dataset = summary["dataset"]
    head = "| 指标 | " + " | ".join(v["version"] for v in summary["versions"]) + " |"
    rule = "|-|" + "-|" * len(summary["versions"])
    lines = [
        "# 评估结果汇总",
        "",
        f"数据集 {dataset['id']} {dataset['version']}（{dataset['size']} 条），"
        f"生成时间 {summary['generated_at']}。",
        "",
        "## 版本对比",
        "",
        head,
        rule,
        "| 通过用例 | "
        + " | ".join(f"{v['cases_passed']}/{v['cases_total']}" for v in summary["versions"])
        + " |",
    ]
    for key in METRIC_KEYS:
        cells = " | ".join(_cell(key, v["metrics"][key]) for v in summary["versions"])
        lines.append(f"| {METRIC_LABELS[key]} | {cells} |")
    lines.append("| 门禁 | " + " | ".join(v["gate"]["result"] for v in summary["versions"]) + " |")
    lines += ["", "## 各版本改动", ""]
    for v in summary["versions"]:
        reasons = "；".join(v["gate"]["reasons"]) or "全部满足"
        title = f"**{v['version']} {v['label']}**（{v['model_id']}，提示词 {v['prompt_version']}）"
        lines.append(f"- {title}：{v['changes']} 门禁：{v['gate']['result']}，{reasons}。")
    if summary["model_comparison"]:
        lines += [
            "",
            "## 模型对比",
            "",
            "| 指标 | " + " | ".join(m["model_id"] for m in summary["model_comparison"]) + " |",
        ]
        lines.append("|-|" + "-|" * len(summary["model_comparison"]))
        for key in METRIC_KEYS:
            cells = " | ".join(_cell(key, m["metrics"][key]) for m in summary["model_comparison"])
            lines.append(f"| {METRIC_LABELS[key]} | {cells} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="汇总评估结果")
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--results-dir", type=Path, default=config.RESULTS_DIR)
    parser.add_argument("--compare-version", default="v3", choices=config.VERSIONS)
    args = parser.parse_args(argv)
    files = args.files or sorted(
        p for p in args.results_dir.glob("*.json") if p.name not in SUMMARY_NAMES
    )
    summary = build_summary(
        load_results(files), config.version_notes(), compare_version=args.compare_version
    )
    args.results_dir.mkdir(parents=True, exist_ok=True)
    out = args.results_dir / "summary.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.results_dir / "summary.md").write_text(render_markdown(summary), encoding="utf-8")
    print(f"已写入 {out} 和 summary.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
