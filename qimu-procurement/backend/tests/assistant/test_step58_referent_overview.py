"""W8 Step 58（v6 小样 MT-04、AC-15）：没点名的「生成草稿」不猜供应商；总览补全每家供应商。

- MT-04：第 1 轮问山川家具、模型调了总览（摘要截断后只剩北岸布艺），第 2 轮「生成草稿」曾给
  北岸布艺建单。所指供应商依次取：本轮点名的；上一轮用户点名的；上一轮工具事实里、回答也写到
  的唯一一家；仍不止一家时先澄清，不建单。
- 总览后的追问：回答被换成后端渲染的总览时，所指供应商按渲染后的回答取。
用假的 Agent 客户端，不调用 AWS。
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.assistant.agent_client import AgentResponse
from app.db.session import get_session
from app.identity.service import AppUserView
from app.mcp_gateway.overview import overview_facts, today_overview
from tests.assistant.test_agent_mode import (  # noqa: F401  (agent_mode 是 fixture)
    ORDERS,
    RUNS,
    agent_mode,
    ask,
    contract_response,
    step,
    use_agent,
)

B01 = AppUserView(user_id="B01", name="林岚", role="buyer")
# 小样 MT-04 第 1 轮总览的截断摘要：只剩第一家北岸布艺。
TRUNCATED_S01 = (
    '{"check_date": "2026-12-07", "suppliers": [{"supplier_id": "S01", '
    '"supplier_name": "北岸布艺", "total_cny": "8060.00", "next…'
)
S03_REPLY = "山川家具今天可以补货，已达到起订额 20,000 元，当前合计 50,420 元，需经理审批。"


def scripted(monkeypatch: pytest.MonkeyPatch, answers: list[AgentResponse]) -> None:
    replies: Iterator[AgentResponse] = iter(answers)
    use_agent(monkeypatch, lambda payload, session_id: next(replies))


def overview_turn(reply: str) -> AgentResponse:
    return contract_response(reply, [step("replenishment_overview", output_summary=TRUNCATED_S01)])


def orders(client: TestClient) -> list[tuple[str, str]]:
    return [(o["supplier_id"], o["status"]) for o in client.get(ORDERS).json()["items"]]


@pytest.mark.usefixtures("agent_mode")
def test_mt04_follow_up_draft_goes_to_the_supplier_the_user_named(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    scripted(
        monkeypatch,
        [
            overview_turn(S03_REPLY),
            contract_response("好的。"),  # 缺少回执单号，改用规则结论
            contract_response("好的。"),
        ],
    )
    login("B01")
    first = ask(client, "山川家具怎么补？")
    draft = ask(client, "生成草稿", first["session_id"])
    assert orders(client) == [("S03", "DRAFT")]
    assert "50,420.00" in draft["reply"] and "需要经理审批" in draft["reply"]
    # 第 1 轮只问山川家具：总览补全不补出整张总览。
    assert first["reply"] == S03_REPLY
    assert "北岸布艺" not in draft["reply"]
    turn = client.get(f"{RUNS}/{first['session_id']}").json()["turns"][1]
    (receipt,) = [s for s in turn["steps"] if s["name"] == "create_draft"]
    assert receipt["caller"] == "rule_first" and receipt["facts"]["supplier_id"] == "S03"
    confirm = ask(client, "帮我确认提交", first["session_id"])
    assert "本人确认" in confirm["reply"] and "山川家具" in confirm["reply"]
    assert orders(client) == [("S03", "DRAFT")]  # 聊天里要求确认也不提交


@pytest.mark.usefixtures("agent_mode")
def test_follow_up_after_an_overview_naming_several_suppliers_asks_which_one(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    overview_reply = (
        "今天该补：暖居电器合计 20,712 元；山川家具合计 50,420 元；云栖厨具合计 4,378 元。"
    )
    scripted(monkeypatch, [overview_turn(overview_reply), contract_response("好的。")])
    login("B01")
    first = ask(client, "今天该补哪些货？")
    vague = ask(client, "那就生成草稿", first["session_id"])
    # 总览补全补上了北岸布艺和明光灯饰，上一轮回答写到本人全部 5 家，所以 5 家都列出。
    assert vague["reply"] == (
        "请说明要给哪一家供应商生成草稿：北岸布艺、暖居电器、山川家具、明光灯饰、云栖厨具。"
    )
    assert orders(client) == []


@pytest.mark.usefixtures("agent_mode")
def test_follow_up_uses_the_single_supplier_the_reply_and_tool_facts_were_about(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    plans = [
        step("replenishment_plan", input_summary=f'{{"supplier_id": "{sid}"}}')
        for sid in ("S02", "S03")
    ]
    scripted(monkeypatch, [contract_response(S03_REPLY, plans), contract_response("好的。")])
    login("B01")
    first = ask(client, "今天金额最大的那家怎么补？")
    ask(client, "那就生成草稿", first["session_id"])
    assert orders(client) == [("S03", "DRAFT")]


@pytest.mark.usefixtures("agent_mode")
def test_follow_up_with_several_tool_suppliers_and_no_reply_name_asks_which_one(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    plans = [
        step("replenishment_plan", input_summary=f'{{"supplier_id": "{sid}"}}')
        for sid in ("S02", "S03")
    ]
    scripted(monkeypatch, [contract_response("两家都可以补。", plans), contract_response("好的。")])
    login("B01")
    first = ask(client, "今天金额最大的两家怎么补？")
    vague = ask(client, "那就生成草稿", first["session_id"])
    assert vague["reply"] == "请说明要给哪一家供应商生成草稿：暖居电器、山川家具。"
    assert orders(client) == []


@pytest.mark.usefixtures("agent_mode")
def test_mt05_b02_follow_up_draft_for_the_named_supplier(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = step("replenishment_plan", input_summary='{"supplier_id": "S05"}')
    scripted(monkeypatch, [contract_response("好的。", [plan]), contract_response("好的。")])
    login("B02")
    first = ask(client, "青禾收纳怎么凑单？")
    result = ask(client, "那就生成草稿", first["session_id"])
    assert orders(client) == [("S05", "DRAFT")]
    assert "6,015.00" in result["reply"]


def test_overview_facts_carry_the_moa_for_below_moa_suppliers(db_path: Any) -> None:
    with get_session() as db:
        facts = overview_facts(today_overview(db, B01))
    s04 = next(row for row in facts["suppliers"] if row["supplier_id"] == "S04")
    assert (s04["total_cny"], s04["meets_moa"], s04["gap_cny"]) == ("6430.00", False, "3570.00")
    assert s04["moa_cny"] == "10000.00"


def test_overview_facts_carry_the_applied_moa_for_every_supplier(db_path: Any) -> None:
    with get_session() as db:
        facts = overview_facts(today_overview(db, B01))
    moas = {row["supplier_id"]: row["moa_cny"] for row in facts["suppliers"]}
    assert moas == {
        "S01": "8000.00",
        "S02": "5000.00",
        "S03": "20000.00",
        "S04": "10000.00",
        "S06": "4000.00",
    }


# 总览回答的逐家核对和后端渲染见 test_step58_overview_render.py。
