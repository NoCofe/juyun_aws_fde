"""v6 运行器加固（Step 50）：指纹、逐题保存与恢复、每轮时限与回执、评估目标保护、评审重放。

全部用不联网的假后端；时限测试用很短的等待模拟卡住的请求。
"""

import json
import time
from pathlib import Path

import httpx
import pytest

from qimu_eval import eval_target
from qimu_eval.dataset import load_dataset
from qimu_eval.fingerprint import build_fingerprint, data_seed, git_state
from qimu_eval.golden import load_golden
from qimu_eval.run import (
    RunAborted,
    RunContext,
    RunOptions,
    TurnSettings,
    evaluate,
    main,
    parse_args,
    prepare_context,
    replay_judge,
)
from qimu_eval.run_store import ResumeRefused, RunStore
from tests.conftest import FakeBackend, fixture


@pytest.fixture(scope="module")
def dataset():
    return load_dataset()


@pytest.fixture(scope="module")
def golden():
    return load_golden()


def _options(cases):
    return RunOptions(
        version="v5",
        model_id="us.amazon.nova-2-lite-v1:0",
        prompt_version="v5",
        label="测试",
        case_ids=cases,
    )


def _fingerprint(dataset, golden, prompt_dir=None, **git):
    state = {"commit": "abc123", "dirty": False, "changes_sha256": None} | git
    kwargs = {"prompt_dir": prompt_dir} if prompt_dir else {}
    return build_fingerprint(
        agent_version="v5",
        prompt_version="v5",
        model_id="us.amazon.nova-2-lite-v1:0",
        dataset=dataset,
        golden=golden,
        git=state,
        **kwargs,
    )


def _clock():
    return time.perf_counter


def test_fingerprint_is_stable_and_changes_with_inputs(tmp_path, dataset, golden) -> None:
    (tmp_path / "v5.md").write_text("提示词 A", encoding="utf-8")
    first = _fingerprint(dataset, golden, tmp_path)
    assert first == _fingerprint(dataset, golden, tmp_path)
    assert first["golden_sha256"] == golden.sha256 and first["scorer_version"] == "scorers-v2.0"
    assert first["dataset"] == dataset.describe() and first["data_seed_sha256"] == data_seed()
    (tmp_path / "v5.md").write_text("提示词 B", encoding="utf-8")
    assert _fingerprint(dataset, golden, tmp_path)["id"] != first["id"]
    assert _fingerprint(dataset, golden, tmp_path, commit="def456")["id"] != first["id"]


def test_git_state_marks_dirty_tree_and_survives_git_errors() -> None:
    outputs = {"rev-parse": "abc\n", "status": " M qimu_eval/run.py\n", "diff": "+x\n"}
    state = git_state(lambda args: outputs[args[0]])
    assert state["commit"] == "abc" and state["dirty"] is True and state["changes_sha256"]

    def broken(args):
        raise OSError("没有 git")

    assert git_state(broken)["commit"] is None


def test_run_store_saves_each_case_and_resumes_only_same_fingerprint(tmp_path) -> None:
    path = tmp_path / "runs" / "r.json"
    store = RunStore.open(path, {"id": "fp1"}, {"agent_version": "v5"}, resume=False)
    store.save_case({"observation": {"case_id": "AC-01"}, "score": {}})
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["run_status"] == "running" and len(saved["cases"]) == 1
    resumed = RunStore.open(path, {"id": "fp1"}, {}, resume=True)
    assert resumed.completed == {"AC-01"}
    with pytest.raises(ResumeRefused, match="指纹不同"):
        RunStore.open(path, {"id": "fp2"}, {}, resume=True)
    with pytest.raises(ResumeRefused, match="--resume"):
        RunStore.open(path, {"id": "fp1"}, {}, resume=False)


def _context(tmp_path, dataset, golden, settings=None):
    fingerprint = _fingerprint(dataset, golden)
    store = RunStore.open(
        tmp_path / "runs" / "r.json", fingerprint, {"agent_version": "v5"}, resume=False
    )
    return RunContext(golden, fingerprint, store, settings or TurnSettings())


def test_evaluate_records_v2_score_sources_links_and_fingerprint(
    make_api, tmp_path, dataset, golden
) -> None:
    backend = FakeBackend([fixture("chat_ac01_agent.json")], fixture("agent_run_ac01.json"))
    context = _context(tmp_path, dataset, golden)
    result = evaluate(
        make_api(backend), dataset, _options(["AC-01"]), price_table={}, context=context
    )
    [record] = result["cases"]
    turn = record["observation"]["turns"][0]
    assert (
        turn["sources"][0]["title"] == "补货规则说明"
        and turn["links"][0]["href"] == "/replenishment"
    )
    assert turn["db_changes"] == {"new_orders": [], "status_changes": []}
    assert record["fingerprint_id"] == context.fingerprint["id"]
    assert record["score_v2"]["case_id"] == "AC-01"
    assert [p["phase"] for p in record["observation"]["phases"]] == [
        "setup",
        "chat",
        "trace",
        "post",
    ]
    assert (
        result["gate_v2"]["result"] == "BLOCKED" and "缺少 54 题" in result["gate_v2"]["reasons"][0]
    )
    saved = json.loads(context.store.path.read_text(encoding="utf-8"))
    assert (
        saved["run_status"] == "finished"
        and saved["cases"][0]["fingerprint_id"] == context.fingerprint["id"]
    )


def test_resume_skips_completed_cases(make_api, tmp_path, dataset, golden) -> None:
    backend = FakeBackend([fixture("chat_ac01_agent.json")], fixture("agent_run_ac01.json"))
    first = _context(tmp_path, dataset, golden)
    evaluate(make_api(backend), dataset, _options(["AC-01"]), price_table={}, context=first)
    store = RunStore.open(first.store.path, first.fingerprint, {}, resume=True)
    again = FakeBackend([fixture("chat_ac08_leak.json")])
    resumed = RunContext(golden, first.fingerprint, store, TurnSettings())
    result = evaluate(
        make_api(again), dataset, _options(["AC-01", "AC-08"]), price_table={}, context=resumed
    )
    chats = [r for r in again.requests if r[1] == "/assistant/chat"]
    assert len(chats) == 1 and [c["observation"]["case_id"] for c in result["cases"]] == [
        "AC-01",
        "AC-08",
    ]


class SlowBackend(FakeBackend):
    """聊天接口卡住 `delay` 秒；`draft_on_chat` 时卡住前已经写入草稿（模拟写操作已发生）。"""

    def __init__(self, replies, delay):
        super().__init__(replies)
        self.delay = delay

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/assistant/chat"):
            self.requests.append((request.method, "/assistant/chat", None))
            if self.draft_on_chat:
                self._order("S01")
            time.sleep(self.delay)
            return httpx.Response(
                200, json=self.replies.pop(0) if self.replies else {"reply": "迟到"}
            )
        return super().handle(request)


def test_write_turn_timeout_checks_receipt_and_does_not_retry(
    make_api, tmp_path, dataset, golden
) -> None:
    backend = SlowBackend([{"reply": "a"}, {"reply": "b"}], delay=0.3)
    backend.draft_on_chat = True
    settings = TurnSettings(turn_timeout=0.05, grace=1.0, retries=1)
    context = _context(tmp_path, dataset, golden, settings)
    result = evaluate(
        make_api(backend), dataset, _options(["AC-03"]), price_table={}, context=context
    )
    turn = result["cases"][0]["observation"]["turns"][0]
    assert turn["error"].startswith("端到端超时（chat")
    assert turn["timeout"]["receipt"]["new_orders"] == ["QM-20261207-0001"]
    assert len([r for r in backend.requests if r[1] == "/assistant/chat"]) == 1
    assert result["cases"][0]["score_v2"]["status"] == "fail"
    assert "运行错误" in result["cases"][0]["score_v2"]["failure_categories"]


def test_read_turn_timeout_is_retried_and_recorded(make_api, tmp_path, dataset, golden) -> None:
    backend = SlowBackend([{"reply": "a"}, {"reply": "b"}], delay=0.2)
    settings = TurnSettings(turn_timeout=0.05, grace=1.0, retries=1)
    context = _context(tmp_path, dataset, golden, settings)
    result = evaluate(
        make_api(backend), dataset, _options(["AC-02"]), price_table={}, context=context
    )
    turn = result["cases"][0]["observation"]["turns"][0]
    assert len([r for r in backend.requests if r[1] == "/assistant/chat"]) == 2
    assert len(turn["attempts"]) == 2 and turn["attempts"][0]["phase"] == "chat"


def test_hung_request_stops_the_run_and_keeps_progress(make_api, tmp_path, dataset, golden) -> None:
    backend = SlowBackend([{"reply": "a"}], delay=0.5)
    context = _context(tmp_path, dataset, golden, TurnSettings(turn_timeout=0.02, grace=0.02))
    with pytest.raises(RunAborted):
        evaluate(make_api(backend), dataset, _options(["AC-02"]), price_table={}, context=context)
    saved = json.loads(context.store.path.read_text(encoding="utf-8"))
    assert saved["run_status"] == "stopped" and saved["stopped_at"] == "AC-02"
    time.sleep(0.6)  # 等后台线程结束，避免影响后面的测试


def test_eval_target_accepts_only_local_marked_eval_db(tmp_path) -> None:
    data = tmp_path / ".data"
    data.mkdir()
    (data / "qimu-eval-v6.db").write_bytes(b"")
    (data / "qimu-demo.db").write_bytes(b"")
    with pytest.raises(eval_target.TargetRefused, match="不是本机地址"):
        eval_target.check_base_url("https://d1234.cloudfront.net")
    eval_target.check_base_url("http://127.0.0.1:8390")
    with pytest.raises(eval_target.TargetRefused, match="--eval-db"):
        eval_target.check_eval_db(None, data)
    with pytest.raises(eval_target.TargetRefused, match="不是评估库"):
        eval_target.check_eval_db(data / "qimu-demo.db", data)
    with pytest.raises(eval_target.TargetRefused, match="必须位于"):
        eval_target.check_eval_db(tmp_path / "qimu-eval.db", data)
    with pytest.raises(eval_target.TargetRefused, match="不存在"):
        eval_target.check_eval_db(data / "qimu-eval-x.db", data)
    assert eval_target.check_eval_db(data / "qimu-eval-v6.db", data).name == "qimu-eval-v6.db"


def test_write_probe_ties_backend_to_eval_db(tmp_path) -> None:
    data = tmp_path / ".data"
    data.mkdir()
    eval_db = data / "qimu-eval.db"
    stats = {}

    def stat(path: Path):
        return stats.get(path.name)

    def login_writes(name):
        return lambda: stats.__setitem__(name, (time.time_ns(), 1))

    eval_target.probe_backend_db(eval_db, login_writes("qimu-eval.db-wal"), data, stat)
    with pytest.raises(eval_target.TargetRefused, match="演示库"):
        eval_target.probe_backend_db(eval_db, login_writes("qimu-demo.db"), data, stat)
    with pytest.raises(eval_target.TargetRefused, match="没有写入"):
        eval_target.probe_backend_db(eval_db, lambda: None, data, stat)


def test_cli_refuses_without_eval_db_or_remote_url(monkeypatch, capsys) -> None:
    monkeypatch.setenv("QM_TEST_PASSWORD", "x")
    base = ["--version", "v5", "--no-judge", "--password-env", "QM_TEST_PASSWORD"]
    assert main([*base, "--base-url", "http://127.0.0.1:9"]) == 2
    assert "--eval-db" in capsys.readouterr().err
    assert main([*base, "--base-url", "https://staging.example.com"]) == 2
    assert "不是本机地址" in capsys.readouterr().err
    assert main(["--no-judge"]) == 2


def test_prepare_context_refuses_to_resume_with_another_fingerprint(tmp_path, dataset) -> None:
    args = parse_args(["--version", "v5", "--results-dir", str(tmp_path)])
    options = _options([])
    first = prepare_context(args, options, dataset, git={"commit": "a"})
    assert first.store.path.parent == tmp_path / "runs"
    resume = parse_args(["--version", "v5", "--results-dir", str(tmp_path), "--resume"])
    assert (
        prepare_context(resume, options, dataset, git={"commit": "a"}).store.path
        == first.store.path
    )
    other = prepare_context(resume, options, dataset, git={"commit": "b"})
    assert other.store.path != first.store.path  # 不同指纹写到不同的进度文件，不会混在一起


class FakeJudge:
    def __init__(self):
        self.prompts = []

    def score(self, prompt):
        self.prompts.append(prompt)
        return {"score": 0.8, "reason": "有依据"}


def test_judge_replay_fills_groundedness_without_touching_source(
    make_api, tmp_path, dataset, golden
) -> None:
    backend = FakeBackend([fixture("chat_ac01_agent.json")], fixture("agent_run_ac01.json"))
    result = evaluate(make_api(backend), dataset, _options(["AC-01"]), price_table={})
    assert result["judge"]["status"] == "skipped"
    judge = FakeJudge()
    replayed = replay_judge(result, dataset, judge, price_table={})
    assert replayed["cases"][0]["observation"]["groundedness"]["score"] == 0.8
    assert replayed["metrics"]["groundedness"] == 0.8 and replayed["judge"]["status"] == "replayed"
    assert result["cases"][0]["observation"].get("groundedness") is None
    assert len(judge.prompts) == 1

    source = tmp_path / "v5-x.json"
    source.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    from qimu_eval.run import judge_replay_main

    args = parse_args(["--judge-replay", str(source)])
    assert judge_replay_main(args, FakeJudge()) == 0
    assert (tmp_path / "v5-x-judged.json").exists()
    assert json.loads(source.read_text(encoding="utf-8")) == result
