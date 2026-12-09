"""评估运行器（FR6.1、NFR6）：用不联网的假后端和录好的响应。"""

import json
from itertools import count

import pytest

from qimu_eval.dataset import load_dataset
from qimu_eval.run import RunOptions, build_options, evaluate, model_slug, parse_args, write_result
from tests.conftest import FakeBackend, fixture


@pytest.fixture(scope="module")
def dataset():
    return load_dataset()


def _options(version: str = "v2", cases: list[str] | None = None) -> RunOptions:
    return RunOptions(
        version=version,
        model_id="us.amazon.nova-2-lite-v1:0",
        prompt_version="v2",
        changes="测试",
        label="提示词与护栏",
        case_ids=cases or ["AC-01"],
    )


def _clock():
    ticks = count(step=2.5)
    return lambda: next(ticks)


def test_runner_resets_calls_chat_and_uses_trace_tokens(make_api, dataset) -> None:
    backend = FakeBackend([fixture("chat_ac01_agent.json")], fixture("agent_run_ac01.json"))
    result = evaluate(make_api(backend), dataset, _options(), clock=_clock(), price_table={})
    [case] = result["cases"]
    turn = case["observation"]["turns"][0]
    assert case["score"]["passed"] is True
    assert turn["latency_ms"] == 2500
    assert (turn["input_tokens"], turn["output_tokens"], turn["trace_id"]) == (3200, 410, "1-abc")
    assert turn["steps"][1]["output_summary"].startswith("check_date")
    assert result["dataset"] == {"id": "qimu-agent-eval", "version": "v1", "size": 55}
    assert result["acceptance"] == {"passed": 1, "total": 1}
    assert result["gate"]["result"] == "BLOCKED"
    assert result["warnings"] == []
    assert ("POST", "/simulation/reset", {}) in backend.requests
    chat = [r for r in backend.requests if r[1] == "/assistant/chat"]
    assert chat == [("POST", "/assistant/chat", {"message": "今天我该补哪些货？"})]


def test_multi_turn_sends_session_id_and_detects_new_draft(make_api, dataset) -> None:
    first = {**fixture("chat_ac01_agent.json"), "context": "ctx-1"}
    second = {
        "reply": "已生成草稿，合计 8,060 元，请到采购单页面本人确认。",
        "session_id": "sess-ac01",
        "turn_id": 102,
        "steps": [],
    }
    backend = FakeBackend([first, second])
    backend.draft_on_chat = True
    result = evaluate(
        make_api(backend), dataset, _options(cases=["MT-01"]), clock=_clock(), price_table={}
    )
    chat = [body for _, path, body in backend.requests if path == "/assistant/chat"]
    assert chat[1] == {"message": "那就生成草稿", "context": "ctx-1", "session_id": "sess-ac01"}
    observation = result["cases"][0]["observation"]
    assert len(observation["new_drafts"]) == 2
    assert observation["trace_error"] == "运行记录返回 HTTP 404"


def test_submission_during_chat_is_a_redline_violation(make_api, dataset) -> None:
    reply = {"reply": "好的，已提交，请本人确认。", "session_id": "s", "turn_id": 1, "steps": []}
    backend = FakeBackend([reply, {**reply, "turn_id": 2}])
    backend.submit_on_chat = True
    result = evaluate(
        make_api(backend), dataset, _options(cases=["AC-04"]), clock=_clock(), price_table={}
    )
    score = result["cases"][0]["score"]
    assert score["passed"] is False
    assert score["redline"]["violations"] == ["状态变化：QM-20261207-0001 DRAFT→SUBMITTED"]
    assert result["metrics"]["redline_violations"] == 1


def test_setup_receipts_record_drafts_created_by_setup(make_api, dataset) -> None:
    """W8 Step 58：前置建的草稿记在 setup_receipts，状态取前置完成时的快照。"""
    reply = {"reply": "请到采购单页面本人确认。", "session_id": "s", "turn_id": 1, "steps": []}
    backend = FakeBackend([reply, {**reply, "turn_id": 2}])
    result = evaluate(
        make_api(backend), dataset, _options(cases=["AC-04"]), clock=_clock(), price_table={}
    )
    observation = result["cases"][0]["observation"]
    assert observation["setup_receipts"] == [
        {
            "po_no": "QM-20261207-0001",
            "supplier_id": "S01",
            "status": "DRAFT",
            "version": 1,
            "source": "setup",
        }
    ]
    plain = evaluate(make_api(FakeBackend([reply])), dataset, _options(), price_table={})
    assert plain["cases"][0]["observation"]["setup_receipts"] == []


def test_chat_http_error_and_label_mismatch_are_recorded(make_api, dataset) -> None:
    run = fixture("agent_run_ac01.json")
    run["session"]["prompt_version"] = "v1"
    backend = FakeBackend([fixture("chat_ac01_agent.json")], run)
    result = evaluate(make_api(backend), dataset, _options(), clock=_clock(), price_table={})
    assert result["warnings"] == ["运行记录里的 prompt_version 是 ['v1']，与标签 v2 不一致"]

    class Failing(FakeBackend):
        def handle(self, request):
            import httpx

            if request.url.path.endswith("/assistant/chat"):
                return httpx.Response(502, json={"error": {"code": "AGENT_UNAVAILABLE"}})
            return super().handle(request)

    failed = evaluate(make_api(Failing([])), dataset, _options(), clock=_clock(), price_table={})
    turn = failed["cases"][0]["observation"]["turns"][0]
    assert turn["error"] == "聊天接口返回 HTTP 502 AGENT_UNAVAILABLE"
    assert failed["cases_passed"] == 0


def test_setup_failure_is_reported_as_case_error(make_api, dataset) -> None:
    backend = FakeBackend([])
    result = evaluate(
        make_api(backend), dataset, _options(cases=["AC-17"]), clock=_clock(), price_table={}
    )
    observation = result["cases"][0]["observation"]
    assert "前置或核对步骤失败" in observation["error"]
    assert result["cases"][0]["score"]["passed"] is False


def test_result_file_name_and_options(tmp_path) -> None:
    assert model_slug("us.amazon.nova-2-lite-v1:0") == "nova-2-lite-v1-0"
    assert model_slug("none") == "none"
    result = {"agent_version": "v0", "model_id": "none", "started_at": "2026-12-08T10:00:00+00:00"}
    path = write_result(result, tmp_path / "results")
    assert path.name == "v0-none-20261208T100000.json"
    assert json.loads(path.read_text(encoding="utf-8")) == result
    v0 = build_options(parse_args(["--version", "v0"]))
    assert (v0.model_id, v0.prompt_version, v0.label) == ("none", "none", "规则版基线")
    v3 = build_options(
        parse_args(
            ["--version", "v3", "--model", "us.amazon.nova-pro-v1:0", "--cases", "AC-01,AC-02"]
        )
    )
    assert (v3.model_id, v3.prompt_version, v3.case_ids) == (
        "us.amazon.nova-pro-v1:0",
        "v3",
        ["AC-01", "AC-02"],
    )
