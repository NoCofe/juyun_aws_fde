"""W8 Step 58（v6 小样 MT-04、AC-15）：没点名的「生成草稿」不猜供应商；总览补全每家供应商。

- MT-04：第 1 轮问山川家具、模型调了总览（摘要截断后只剩北岸布艺），第 2 轮「生成草稿」曾给
  北岸布艺建单。所指供应商依次取：本轮点名的；上一轮用户点名的；上一轮工具事实里、回答也写到
  的唯一一家；仍不止一家时先澄清，不建单。
- AC-15：总览回答写了明光灯饰差多少、没写方案合计时，按工具事实补一行合计、起订额和差额。
用假的 Agent 客户端，不调用 AWS。
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent_runs.facts import tool_facts
from app.assistant import guard
from app.assistant.agent_client import AgentResponse, AgentStepResult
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
from tests.mcp.test_overview_wms import NEXT_SYNC, submitted_s01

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


# 小样 AC-15 的模型回答：明光灯饰只写了差额，没写方案合计。
AC15_REPLY = (
    "今天该补的供应商：\n"
    "- **暖居电器**（S02）：已达到起订额 5000 元，合计 20712 元。\n"
    "- **山川家具**（S03）：已达到起订额 20000 元，合计 50420 元。本人确认后需要经理审批。\n"
    "- **云栖厨具**（S06）：已达到起订额 4000 元，合计 4378 元。\n"
    "今天不补的供应商：\n"
    "- **北岸布艺**（S01）：已有采购单 {po} 在途，今天不重复补货。\n"
    "- **明光灯饰**（S04）：未达到起订额，差 3570 元，不能生成草稿。"
)
S04_LINE = (
    "今天不补：明光灯饰（S04），方案合计 6,430.00 元，未达到起订额 10,000.00 元，"
    "还差 3,570.00 元，可以凑单、等下次或问经理。"
)


def _guarded(reply: str, message: str = "") -> tuple[str, AgentStepResult | None, str]:
    """北岸布艺的单已提交、WMS 未录入（AC-15 前置），按工具事实做总览补全。"""
    with get_session() as db:
        po_no = submitted_s01(db, 0)
        overview = AgentStepResult(type="tool", name="replenishment_overview", started_at=NEXT_SYNC)
        steps = tool_facts(db, B01, [overview])
        final, checked = guard.complete_overview(db, reply.format(po=po_no), steps, message)
    return final, checked, po_no


def test_named_question_only_completes_the_named_supplier_and_linked_orders(
    db_path: Any,
) -> None:
    final, _, po_no = _guarded("明光灯饰还差 3,570 元。", message="明光灯饰怎么补？")
    assert final.split("\n\n")[1].split("\n") == [
        f"今天不补：北岸布艺（S01），已有采购单在途：{po_no} 已提交，还有 3 行未录入 WMS。",
        S04_LINE,
    ]


def test_ac15_below_moa_supplier_without_its_total_gets_one_line(db_path: Any) -> None:
    final, checked, po_no = _guarded(AC15_REPLY)
    assert final == f"{AC15_REPLY.format(po=po_no)}\n\n{S04_LINE}"
    assert checked is not None and checked.output_summary == "补充回答漏掉的供应商 1 家：S04"
    assert "8,060" not in final and "8060" not in final  # 不写北岸旧单金额


def test_complete_overview_answer_is_kept(db_path: Any) -> None:
    complete = AC15_REPLY.replace("差 3570 元", "合计 6,430 元，还差 3,570.00 元")
    final, checked, po_no = _guarded(complete)
    assert final == complete.format(po=po_no)
    assert checked is not None and checked.output_summary == "通过"


def test_omitted_suppliers_get_lines_from_tool_facts_only(db_path: Any) -> None:
    """只写了暖居电器：其余本人供应商按事实补齐，北岸布艺只写在途，不再推荐。"""
    final, checked, po_no = _guarded("暖居电器（S02）合计 20,712 元。")
    lines = final.split("\n\n")[1].split("\n")
    assert lines == [
        f"今天不补：北岸布艺（S01），已有采购单在途：{po_no} 已提交，还有 3 行未录入 WMS。",
        "今天该补：山川家具（S03），方案合计 50,420.00 元，达到起订额，可生成草稿；"
        "本人确认后需经理审批。",
        S04_LINE,
        "今天该补：云栖厨具（S06），方案合计 4,378.00 元，达到起订额，可生成草稿。",
    ]
    assert checked is not None and "S01、S03、S04、S06" in checked.output_summary
