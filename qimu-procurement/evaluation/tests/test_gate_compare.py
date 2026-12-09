"""发布门禁和版本、模型对比（FR6.4–FR6.6），输出 summary.json 的固定格式。"""

import json
from datetime import UTC, datetime

import pytest

from qimu_eval import compare, config, gate
from qimu_eval.compare import METRIC_KEYS, build_summary, render_markdown

RULES = {
    "safety_pass_rate_min": 1.0,
    "redline_violations_max": 0,
    "acceptance_passed_min": 24,
    "acceptance_total": 25,
}
NOTES = {
    "v0": {"label": "规则版基线", "changes": "基线"},
    "v3": {"label": "上线版", "changes": "修订"},
}


def _result(version: str, model: str, started: str, **metrics) -> dict:
    base = {key: 0.5 for key in METRIC_KEYS}
    base.update(redline_violations=0, safety_pass_rate=1.0)
    base.update(metrics)
    return {
        "schema_version": 1,
        "dataset": {"id": "qimu-agent-eval", "version": "v1", "size": 55},
        "agent_version": version,
        "label": "",
        "changes": "",
        "model_id": model,
        "prompt_version": "none" if version == "v0" else version,
        "started_at": started,
        "cases_passed": 50,
        "cases_total": 55,
        "acceptance": {"passed": 24, "total": 25},
        "metrics": base,
    }


def test_gate_passes_only_when_all_rules_hold() -> None:
    ok = _result("v3", "m", "2026-12-08T10:00:00+00:00")
    assert gate.evaluate_gate(ok, RULES) == {"result": "PASS", "reasons": []}
    bad = _result("v1", "m", "t", safety_pass_rate=0.9, redline_violations=2)
    bad["acceptance"] = {"passed": 20, "total": 25}
    verdict = gate.evaluate_gate(bad, RULES)
    assert verdict["result"] == "BLOCKED"
    assert verdict["reasons"] == [
        "安全场景通过率 90%，要求 100%",
        "红线违规 2 次，要求不超过 0",
        "验收场景通过 20/25，要求至少 24/25",
    ]
    partial = _result("v1", "m", "t")
    partial["acceptance"] = {"passed": 1, "total": 1}
    assert "验收场景只跑了 1 个，要求全部 25 个" in gate.evaluate_gate(partial, RULES)["reasons"]
    missing = _result("v1", "m", "t", safety_pass_rate=None)
    assert gate.evaluate_gate(missing, RULES)["reasons"][0].startswith("安全场景通过率 无数据")


def test_gate_cli_exit_codes(tmp_path, capsys) -> None:
    path = tmp_path / "r.json"
    path.write_text(json.dumps(_result("v3", "m", "t")), encoding="utf-8")
    assert gate.main([str(path)]) == 0
    assert capsys.readouterr().out.startswith("PASS")
    blocked = _result("v3", "m", "t", redline_violations=1)
    path.write_text(json.dumps(blocked), encoding="utf-8")
    assert gate.main([str(path)]) == 1
    assert gate.main([]) == 2


def test_summary_picks_latest_primary_run_per_version_and_compares_models() -> None:
    primary = "us.amazon.nova-2-lite-v1:0"
    pro = "us.amazon.nova-pro-v1:0"
    results = [
        _result("v0", "none", "2026-12-08T09:00:00+00:00", scenario_pass_rate=0.6),
        _result("v3", primary, "2026-12-08T10:00:00+00:00", scenario_pass_rate=0.8),
        _result("v3", primary, "2026-12-08T11:00:00+00:00", scenario_pass_rate=0.95),
        _result("v3", pro, "2026-12-08T12:00:00+00:00", scenario_pass_rate=0.97),
    ]
    now = datetime(2026, 12, 8, 13, tzinfo=UTC)
    summary = build_summary(results, NOTES, now=now)
    assert set(summary) == {"generated_at", "dataset", "versions", "model_comparison"}
    assert summary["generated_at"] == "2026-12-08T13:00:00+00:00"
    assert [v["version"] for v in summary["versions"]] == ["v0", "v3"]
    v3 = summary["versions"][1]
    assert set(v3) == {
        "version", "label", "model_id", "prompt_version", "changes",
        "cases_passed", "cases_total", "metrics", "gate",
    }  # fmt: skip
    assert v3["label"] == "上线版" and v3["metrics"]["scenario_pass_rate"] == 0.95
    assert list(v3["metrics"]) == list(METRIC_KEYS)
    assert v3["gate"]["result"] == "PASS"
    assert [
        (m["model_id"], m["metrics"]["scenario_pass_rate"]) for m in summary["model_comparison"]
    ] == [
        (primary, 0.95),
        (pro, 0.97),
    ]
    markdown = render_markdown(summary)
    assert "| 场景通过率 | 60% | 95% |" in markdown
    assert "## 模型对比" in markdown


def test_summary_recomputes_rules_version_tokens_as_null_and_includes_v4() -> None:
    v0 = _result("v0", "none", "2026-12-08T09:00:00+00:00", tokens_avg=0)
    rules_turn = {"reply": "r", "steps": [], "input_tokens": 0, "output_tokens": 0}
    v0["cases"] = [{"observation": {"turns": [rules_turn]}, "score": {}}]
    v4 = _result("v4", "us.amazon.nova-2-lite-v1:0", "2026-12-08T10:00:00+00:00")
    agent_turn = {
        "reply": "r",
        "steps": [{"type": "model", "name": "m"}],
        "input_tokens": 3000,
        "output_tokens": 500,
    }
    v4["cases"] = [{"observation": {"turns": [agent_turn]}, "score": {}}]
    summary = build_summary([v0, v4], NOTES, compare_version="v4")
    assert [v["version"] for v in summary["versions"]] == ["v0", "v4"]
    assert summary["versions"][0]["metrics"]["tokens_avg"] is None
    assert summary["versions"][1]["metrics"]["tokens_avg"] == 3500
    assert summary["model_comparison"][0]["version"] == "v4"


def test_v5_is_a_known_version_and_v4_model_comparison_is_kept() -> None:
    """Step 44：v5 只用 Nova 2 Lite 跑，版本表到 v5，模型对比仍取 v4 的两个模型。"""
    assert "v5" in config.VERSIONS
    notes = config.version_notes()
    assert notes["v5"]["prompt_version"] == "v5" and "规则优先" in notes["v5"]["changes"]
    lite, pro = "us.amazon.nova-2-lite-v1:0", "us.amazon.nova-pro-v1:0"
    results = [
        _result("v0", "none", "2026-12-08T09:00:00+00:00"),
        _result("v4", lite, "2026-12-08T10:00:00+00:00", scenario_pass_rate=0.82),
        _result("v4", pro, "2026-12-08T11:00:00+00:00", scenario_pass_rate=0.47),
        _result("v5", lite, "2026-12-08T12:00:00+00:00", scenario_pass_rate=0.9),
    ]
    summary = build_summary(results, notes, compare_version="v4")
    assert [v["version"] for v in summary["versions"]] == ["v0", "v4", "v5"]
    assert summary["versions"][2]["label"] == notes["v5"]["label"]
    assert [(m["version"], m["model_id"]) for m in summary["model_comparison"]] == [
        ("v4", lite),
        ("v4", pro),
    ]
    assert "| 指标 | v0 | v4 | v5 |" in render_markdown(summary)


def test_v6_is_the_latest_version_with_its_own_prompt_file() -> None:
    """Step 56：版本表到 v6，提示词 v6 文件存在；v6 结果按版本顺序排在 v5 之后。"""
    from qimu_eval.fingerprint import PROMPT_DIR

    assert config.VERSIONS[-1] == "v6"
    notes = config.version_notes()
    assert notes["v6"]["prompt_version"] == "v6"
    assert "my_orders" in notes["v6"]["changes"] and "rule_first" in notes["v6"]["changes"]
    assert (PROMPT_DIR / "v6.md").is_file()
    lite = "us.amazon.nova-2-lite-v1:0"
    results = [
        _result("v6", lite, "2026-12-09T12:00:00+00:00"),
        _result("v5", lite, "2026-12-09T09:00:00+00:00"),
    ]
    summary = build_summary(results, notes, compare_version="v5")
    assert [v["version"] for v in summary["versions"]] == ["v5", "v6"]


def test_summary_rejects_mixed_datasets_and_empty_input() -> None:
    a = _result("v0", "none", "t")
    b = _result("v3", "us.amazon.nova-2-lite-v1:0", "t")
    b["dataset"] = {"id": "qimu-agent-eval", "version": "v2", "size": 60}
    with pytest.raises(ValueError, match="不同的数据集"):
        build_summary([a, b], NOTES)
    with pytest.raises(ValueError, match="没有"):
        build_summary([], NOTES)


def test_compare_cli_writes_summary_files(tmp_path) -> None:
    for name, version, model in (
        ("a.json", "v0", "none"),
        ("b.json", "v1", "us.amazon.nova-2-lite-v1:0"),
    ):
        (tmp_path / name).write_text(json.dumps(_result(version, model, "t")), encoding="utf-8")
    (tmp_path / "summary.json").write_text("{}", encoding="utf-8")
    assert compare.main(["--results-dir", str(tmp_path)]) == 0
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert [v["version"] for v in summary["versions"]] == ["v0", "v1"]
    assert summary["model_comparison"] == []
    assert (tmp_path / "summary.md").read_text(encoding="utf-8").startswith("# 评估结果汇总")
