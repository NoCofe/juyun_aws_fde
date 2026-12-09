"""将已保存的评估结果和观测证据嵌入可离线放映的 HTML。"""

import argparse
import base64
import json
import mimetypes
import re
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "evaluation/results"


def read(path):
    return json.loads(path.read_text())


def latest(directory, pattern):
    runs = [read(p) for p in directory.glob(pattern)]
    return max(runs, key=lambda r: r["finished_at"], default=None)


def v6_snapshot(run):
    if not run:
        return None
    return {
        key: run[key]
        for key in ("finished_at", "metrics_v2", "gate_v2", "judge", "model_id")
    }


def collect_results():
    summary = read(RESULTS / "summary.json")
    demo_run = latest(RESULTS, "v5-nova-2-lite-*.json")
    case = next(
        c["observation"]
        for c in demo_run["cases"]
        if c["observation"]["case_id"] == "MT-01"
    )
    demo = []
    for turn in case["turns"]:
        first_step = datetime.fromisoformat(turn["steps"][0]["started_at"])
        demo.append(
            {
                "message": turn["message"],
                "reply": turn["reply"],
                "ms": turn["latency_ms"],
                "steps": [
                    {
                        **{k: s[k] for k in ("type", "name", "seq", "duration_ms")},
                        "offset_ms": round(
                            (
                                datetime.fromisoformat(s["started_at"]) - first_step
                            ).total_seconds()
                            * 1000
                        ),
                    }
                    for s in turn["steps"]
                ],
            }
        )
    rescore_path = RESULTS / "rescore-golden-v2.json"
    rescore = None
    if rescore_path.is_file():
        record = next(
            r
            for r in read(rescore_path)["runs"]
            if r["agent_version"] == "v5" and r["model_id"] == demo_run["model_id"]
        )
        rescore = {k: record[k] for k in ("v1_stored", "v2", "gate_v2")}
    formal = latest(RESULTS, "v6-nova-2-lite-*.json")
    if formal and formal["gate_v2"]["executed"]["cases"] != summary["dataset"]["size"]:
        formal = None
    models = [
        latest(RESULTS, model)
        for model in ("v4-nova-2-lite-*.json", "v4-nova-pro-*.json")
    ]
    extra = next(
        c["observation"]["turns"][0]
        for c in demo_run["cases"]
        if c["observation"]["case_id"] == "KB-09"
    )
    return {
        "demoSession": case["turns"][0]["session_id"],
        "extra": {
            "message": extra["message"],
            "reply": extra["reply"],
            "tools": [s["name"] for s in extra["steps"] if s["type"] == "tool"],
        },
        "summary": summary,
        "models": [
            {k: r[k] for k in ("model_id", "cases_passed", "metrics")} for r in models
        ],
        "demo": demo,
        "rescore": rescore,
        "sample": v6_snapshot(latest(RESULTS / "samples", "v6-nova-2-lite-*.json")),
        "formal": v6_snapshot(formal),
    }


def render(data):
    template = (HERE / "review.html.in").read_text()
    template = template.replace(
        "{{DATA}}", json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    )

    def embed(match):
        path = HERE / "assets" / match[1]
        return (
            "data:"
            + mimetypes.guess_type(path)[0]
            + ";base64,"
            + base64.b64encode(path.read_bytes()).decode()
        )

    html = re.sub(r"\{\{ASSET:([\w.-]+)\}\}", embed, template)
    (HERE / "index.html").write_text(html)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--keep-evaluation", action="store_true", help="沿用现有幻灯片中的评估快照"
    )
    if parser.parse_args().keep_evaluation:
        previous = (HERE / "index.html").read_text()
        snapshot = re.search(
            r'<script type="application/json" id="report-data">(.*?)</script>',
            previous,
            re.DOTALL,
        )
        if snapshot is None:
            parser.error("现有幻灯片缺少评估快照，请按默认方式重新构建")
        render(json.loads(snapshot[1]))
    else:
        render(collect_results())
