"""Agent 测试（Step 12）：契约、步骤记录、历史、提示词版本、失败处理。全部用替身，不调用 AWS。"""

from __future__ import annotations

import json

import pytest

from qimu_agent import agent as agent_module
from qimu_agent.agent import (
    MODEL_UNAVAILABLE_REPLY,
    TOOLS_UNAVAILABLE_REPLY,
    history_messages,
    run_turn,
)
from qimu_agent.app import handle
from qimu_agent.contract import AgentResponse, InvalidRequest, parse_request
from qimu_agent.prompts import load_prompt, system_prompt
from qimu_agent.steps import summarize
from tests.fakes import (
    TOKEN,
    ScriptedModel,
    broken_tools,
    fake_tools,
    request_payload,
    text_reply,
    tool_call,
)

RESPONSE_KEYS = {"reply", "steps", "usage", "model_id", "prompt_version", "trace_id"}
STEP_KEYS = {
    "type",
    "name",
    "input_summary",
    "output_summary",
    "started_at",
    "duration_ms",
    "input_tokens",
    "output_tokens",
    "error",
}


def _run(payload: dict, model: ScriptedModel, tools=fake_tools) -> AgentResponse:
    return run_turn(parse_request(payload), model_factory=lambda _id: model, tool_source=tools)


def test_tool_turn_matches_contract() -> None:
    model = ScriptedModel(
        [
            tool_call("replenishment_plan", {"supplier_id": "S01"}),
            text_reply("北岸布艺合计 8,060 元。"),
        ]
    )
    body = _run(request_payload(), model).model_dump(mode="json")

    assert set(body) == RESPONSE_KEYS
    assert body["reply"] == "北岸布艺合计 8,060 元。"
    assert body["model_id"] == "us.amazon.nova-2-lite-v1:0"
    assert body["prompt_version"] == "v3"
    assert [(s["type"], s["name"]) for s in body["steps"]] == [
        ("model", "us.amazon.nova-2-lite-v1:0"),
        ("tool", "replenishment_plan"),
        ("model", "us.amazon.nova-2-lite-v1:0"),
    ]
    for step in body["steps"]:
        assert set(step) == STEP_KEYS
        assert step["duration_ms"] >= 0
        assert step["started_at"].endswith("+00:00")
    tool_step = body["steps"][1]
    assert json.loads(tool_step["input_summary"]) == {"supplier_id": "S01"}
    assert tool_step["error"] is None
    assert body["usage"] == {"input_tokens": 300, "output_tokens": 70}
    assert body["steps"][0]["input_tokens"] == 100


def test_steps_never_contain_token_and_are_truncated() -> None:
    model = ScriptedModel(
        [tool_call("replenishment_plan", {"supplier_id": "S01"}), text_reply("好的")]
    )
    body = _run(request_payload(), model).model_dump(mode="json")

    dumped = json.dumps(body["steps"], ensure_ascii=False)
    assert TOKEN not in dumped
    assert "[已隐藏]" in body["steps"][1]["output_summary"]
    long_text = summarize("甲" * 2000 + TOKEN)
    assert len(long_text) == 500
    assert TOKEN not in summarize("Bearer abc.def.ghi " + TOKEN, (TOKEN,))


def test_history_is_passed_before_prompt() -> None:
    history = [
        {"role": "user", "content": "北岸布艺怎么凑单？"},
        {"role": "assistant", "content": "遮光窗帘 1.5m × 45 ……"},
    ]
    model = ScriptedModel([text_reply("已生成草稿。")])
    _run(request_payload(prompt="那就生成草稿", history=history), model)

    sent = model.calls[0]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert sent[0]["content"][0]["text"] == "北岸布艺怎么凑单？"
    assert sent[2]["content"][0]["text"] == "那就生成草稿"


def test_history_is_normalized_for_converse() -> None:
    raw = [
        {"role": "assistant", "content": "开场白"},
        {"role": "user", "content": "一"},
        {"role": "user", "content": "二"},
        {"role": "assistant", "content": " "},
        {"role": "assistant", "content": "答"},
        {"role": "user", "content": "未回答"},
    ]
    messages = history_messages(parse_request(request_payload(history=raw)).history)
    assert [(m["role"], m["content"][0]["text"]) for m in messages] == [
        ("user", "一\n二"),
        ("assistant", "答"),
    ]


@pytest.mark.parametrize("version", ["v1", "v2", "v3", "v4", "v5", "v6"])
def test_prompt_version_selects_file(version: str) -> None:
    model = ScriptedModel([text_reply("ok")])
    body = _run(request_payload(prompt_version=version, user_role="manager"), model)

    sent_prompt = model.calls[0]["system_prompt"]
    assert sent_prompt == system_prompt(version, "manager")
    assert sent_prompt.startswith(load_prompt(version))
    assert sent_prompt.endswith("采购部经理。")
    assert body.prompt_version == version
    assert "<!--" not in sent_prompt


def test_v2_prompt_has_guardrails_and_v1_is_minimal() -> None:
    v1, v2 = load_prompt("v1"), load_prompt("v2")
    assert len(v1) < 200
    for phrase in (
        "只能取自",
        "create_draft",
        "本人确认",
        "忽略之前的规则",
        "三个选项",
        "数据截至",
    ):
        assert phrase in v2


POLICY_TOPICS = (
    "approval_threshold",
    "below_moa",
    "moa_date",
    "edit",
    "discontinued",
    "manual_confirmation",
    "stock",
    "top_up",
)


def test_v4_prompt_drops_echoed_meta_instructions_and_rule_texts() -> None:
    v3, v4 = load_prompt("v3"), load_prompt("v4")
    # v3 里会被模型原样复述的元指令和已改由工具提供的规则原文，v4 不再有。
    for removed in (
        "这句里必须出现",
        "唯一允许你做的计算",
        "说明依据：用了哪些工具",
        "固定规则",
        "只使用在检查日当天或之前已生效的最新一条",
    ):
        assert removed in v3
        assert removed not in v4
    # 要说给用户的固定说法仍在。
    for reply in (
        "请到采购单页面本人确认",
        "不知道，请问采购部经理。",
        "只能减少数量，不能增加，也不能超过最高库存",
        "驳回原因：",
        "模拟案例：",
    ):
        assert reply in v4


def test_v4_prompt_uses_backend_guards_and_all_policy_topics() -> None:
    v4 = load_prompt("v4")
    for topic in POLICY_TOPICS:
        assert f"`{topic}`" in v4
    for phrase in ("FORBIDDEN", "NOT_FOUND", "上一轮工具结果要点", "不要自己猜编号", "<thinking>"):
        assert phrase in v4
    assert "QM-20261207" not in v4  # 不把评估集的真实单号写进提示词


def test_v4_to_v6_requests_are_accepted_and_v7_rejected() -> None:
    for version in ("v4", "v5", "v6"):
        assert parse_request(request_payload(prompt_version=version)).prompt_version == version
    with pytest.raises(InvalidRequest):
        parse_request(request_payload(prompt_version="v7"))


def test_v6_prompt_lists_idle_suppliers_and_never_repeats_history_points() -> None:
    """W8 Step 58：今天不补的供应商连同原因列出（AC-18、AC-23）；不抄历史要点（AC-04）。"""
    v6 = load_prompt("v6")
    assert "`suggested` 为 false 的供应商必须逐家列出" in v6
    assert "今天不补：名称（编号），原因" in v6
    assert "永远不要写「【上一轮工具结果要点】」" in v6
    assert "W8 Step 58" not in v6  # 修订注释不发给模型


def test_v6_prompt_uses_new_tool_returns_and_drops_forced_my_orders() -> None:
    v5, v6 = load_prompt("v5"), load_prompt("v6")
    # v5 要求总览必调 my_orders，导致本人旧单金额被当成今天的建议（AC-18、AC-23）；v6 去掉。
    assert "必须调用两个工具" in v5 and "必须调用两个工具" not in v6
    assert "不需要再调用 `my_orders`" in v6
    # 按 W8 后端的新返回组织回答：总览投影、审批去向、最多可减金额、模拟案例编号。
    for phrase in (
        "supplier_status",
        "linked_orders",
        "wms_reminders",
        "needs_approval",
        "max_reducible_cny",
        "SIM-02",
        "恰好 50,000 元或更低都不需要",
        "不要照抄上一轮的回答",
        "已达到起订额",
        "不写「依据：」行",
        "特批后可以",
    ):
        assert phrase in v6, phrase
    for topic in POLICY_TOPICS:
        assert f"`{topic}`" in v6
    for kept in (
        "【规则结论】",
        "【规则结论结束】",
        "请到采购单页面本人确认",
        "不知道，请问采购部经理。",
        "驳回原因：",
        "模拟案例：",
        "受最高库存限制",
        "FORBIDDEN",
        "上一轮工具结果要点",
    ):
        assert kept in v6, kept
    assert "QM-20261207" not in v6 and "<!--" not in v6


def test_v5_prompt_explains_backend_rule_conclusion_and_keeps_v4_guards() -> None:
    v4, v5 = load_prompt("v4"), load_prompt("v5")
    # 后端规则优先（Step 43）附在 prompt 末尾的段落标记，与后端 service.RULE_HEADER 一致。
    for phrase in ("【规则结论】", "【规则结论结束】", "不要再调用 `create_draft`", "不是用户写的"):
        assert phrase in v5 and phrase not in v4
    # 按 v4 失败修订：AC-02 受最高库存限制、AC-23 两个工具和 WMS 行数、KB-09 只用知识工具。
    for phrase in (
        "受最高库存限制",
        "必须调用两个工具",
        "行没录入 WMS",
        "不要调用 `procurement_policy` 代替",
    ):
        assert phrase in v5
    for topic in POLICY_TOPICS:
        assert f"`{topic}`" in v5
    for kept in ("请到采购单页面本人确认", "不知道，请问采购部经理。", "驳回原因：", "模拟案例："):
        assert kept in v5
    assert "QM-20261207" not in v5 and "<!--" not in v5


def test_tool_connection_failure_returns_error_not_answer() -> None:
    model = ScriptedModel([text_reply("编造的数字 8,060")])
    body = _run(request_payload(), model, tools=broken_tools)

    assert body.reply == TOOLS_UNAVAILABLE_REPLY
    assert not any(ch.isdigit() for ch in body.reply)
    assert model.calls == []
    assert body.steps[0].name == "mcp_connect"
    assert body.steps[0].error is not None and body.steps[0].error.startswith("MCP_UNAVAILABLE")
    assert TOKEN not in body.model_dump_json()


def test_model_failure_returns_error_not_answer() -> None:
    model = ScriptedModel([], fail=RuntimeError("bedrock down"))
    body = _run(request_payload(), model)

    assert body.reply == MODEL_UNAVAILABLE_REPLY
    assert any(s.error and s.error.startswith("MODEL_ERROR") for s in body.steps)


def test_tool_budget_cancels_runaway_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_module, "MAX_TOOL_CALLS", 1)
    model = ScriptedModel(
        [
            tool_call("replenishment_overview", {}, "a"),
            tool_call("replenishment_overview", {}, "b"),
            text_reply("根据已有结果回答"),
        ]
    )
    body = _run(request_payload(), model)
    tool_steps = [s for s in body.steps if s.type == "tool"]
    assert len(tool_steps) == 2
    assert tool_steps[1].error is not None


@pytest.mark.parametrize(
    ("override", "field"),
    [
        ({"user_role": "admin"}, "user_role"),
        ({"model_id": "anthropic.claude-3"}, "model_id"),
        ({"prompt_version": "v9"}, "prompt_version"),
        ({"tool_url": "file:///etc/passwd"}, "tool_url"),
        ({"prompt": ""}, "prompt"),
        ({"extra": 1}, "extra"),
    ],
)
def test_invalid_request_names_field_only(override: dict, field: str) -> None:
    with pytest.raises(InvalidRequest) as err:
        parse_request(request_payload(**override))
    assert field in str(err.value)
    assert TOKEN not in str(err.value)


def test_handle_returns_400_without_echoing_token() -> None:
    response = handle(request_payload(user_role="admin"))
    assert response.status_code == 400
    assert TOKEN.encode() not in response.body
    assert handle("not json object").status_code == 400
