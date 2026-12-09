"""Step 36：每轮保存工具结果中的关键实体，下一轮附在助手消息后传给 Agent（FR1.5）。"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from app.agent_runs.entities import TurnEntities, extract, summary_text
from app.assistant import guard
from app.assistant.agent_client import AgentResponse, AgentStepResult
from app.db.session import get_session
from app.identity.service import AppUserView
from app.mcp_gateway import server
from app.purchase import service as purchase
from tests.assistant.test_agent_mode import (  # noqa: F401  (agent_mode 是 fixture)
    RUNS,
    agent_mode,
    ask,
    contract_response,
    principal_of,
    step,
    use_agent,
)

B01 = AppUserView(user_id="B01", name="林岚", role="buyer")


def tool(name: str, output: str, *, error: str | None = None, inp: str = "{}") -> AgentStepResult:
    return AgentStepResult(
        type="tool",
        name=name,
        input_summary=inp,
        output_summary=output,
        started_at=datetime.now(UTC),
        error=error,
    )


def test_extract_keeps_own_suppliers_and_order_numbers_from_successful_tools(
    db_path: Any,
) -> None:
    model = AgentStepResult(
        type="model",
        name="m",
        output_summary="编造 QM-20261207-0099 和 云栖厨具",
        started_at=datetime.now(UTC),
    )
    steps = [
        model,
        tool("replenishment_plan", '{"supplier_id": "S01", "supplier_name": "北岸布艺", …'),
        tool("my_orders", '{"items": [{"po_no": "QM-20261207-0003", "supplier_id": "S05"'),
        tool("replenishment_plan", "FORBIDDEN", error="TOOL_ERROR", inp='{"supplier_id": "S02"}'),
    ]
    with get_session() as db:
        entities = extract(db, B01, steps, None)
    # S05 不归 B01；出错的调用和模型输出都不算工具结果。
    assert entities.suppliers == [("S01", "北岸布艺")]
    assert entities.po_nos == ["QM-20261207-0003"]


def test_extract_completes_order_list_when_summary_is_truncated(db_path: Any) -> None:
    with get_session() as db:
        draft = server._draft(db, B01, "S02")
        entities = extract(db, B01, [tool("my_orders", '{"items": [{"po_…')], None)
    assert entities.po_nos == [draft["po_no"]]


def _confirmed_s01(db: Any) -> str:
    draft = server._draft(db, B01, "S01")
    purchase.confirm_order(db, B01, draft["po_no"], 1)
    db.commit()
    return str(draft["po_no"])


def test_extract_reads_order_numbers_from_full_overview_not_truncated_summary(
    db_path: Any,
) -> None:
    """AC-15：真实单号在 not_replenished[].po_nos 里，摘要截断到 500 字后看不到它。"""
    with get_session() as db:
        po_no = _confirmed_s01(db)
        full = json.dumps(jsonable_encoder(purchase.get_overview(db, B01)), ensure_ascii=False)
        assert po_no in full and full.index(po_no) > 500
        truncated = full[:499] + "…"
        entities = extract(db, B01, [tool("replenishment_overview", truncated)], None)
        assert po_no in entities.po_nos
        plan_step = tool("replenishment_plan", "{…", inp='{"supplier_id": "北岸布艺"}')
        assert po_no in extract(db, B01, [plan_step], None).po_nos
        # 越权或不存在的供应商：工具当时就拒绝了，重查也不提供单号。
        for target in ("S05", "不存在的供应商", ""):
            step = tool("replenishment_plan", "{}", inp=json.dumps({"supplier_id": target}))
            assert extract(db, B01, [step], None).po_nos == []
        assert extract(db, B01, [tool("replenishment_plan", "{}", inp="not json")], None).is_empty()


@pytest.mark.usefixtures("agent_mode")
def test_real_in_transit_order_beyond_truncation_is_not_replaced(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    with get_session() as db:
        po_no = _confirmed_s01(db)

    def fake(payload: dict[str, Any], session_id: str) -> AgentResponse:
        reply = f"北岸布艺今天不用补：已有采购单 {po_no} 在途。暖居电器合计 20,712 元。"
        return contract_response(
            reply, [step("replenishment_overview", output_summary='{"check_date": "2026-12-07", …')]
        )

    use_agent(monkeypatch, fake)
    login("B01")
    result = ask(client, "今天该补哪些货？")
    # 真实在途单号不被当编造替换；回答漏掉的本人供应商使整条换成后端按工具事实渲染的总览，
    # 北岸布艺一行仍写这张真实单号（W8 Step 58，AC-15）。
    assert f"- 北岸布艺（S01），已有采购单在途：{po_no} 已提交" in result["reply"]
    assert guard.NO_ORDER not in result["reply"]
    assert client.get(f"{RUNS}/{result['session_id']}").json()["turns"][0]["status"] == "ok"


def test_entities_round_trip_and_summary_text() -> None:
    entities = TurnEntities(suppliers=[("S02", "暖居电器")], po_nos=["QM-20261207-0001"])
    assert TurnEntities.from_json(entities.to_json()) == entities
    assert summary_text(entities) == (
        "【上一轮工具结果要点】供应商：暖居电器（S02）；单号：QM-20261207-0001"
    )
    assert TurnEntities().to_json() is None and summary_text(TurnEntities()) == ""
    assert TurnEntities.from_json("not json").is_empty()


@pytest.mark.usefixtures("agent_mode")
def test_next_turn_history_carries_supplier_and_order_number(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(payload: dict[str, Any], session_id: str) -> AgentResponse:
        if payload["history"]:
            return contract_response("好的。")
        with get_session() as db:
            draft = server._draft(db, principal_of(payload).user, "S02")
        output = f'{{"created": true, "po_no": "{draft["po_no"]}", "supplier_id": "S02", …'
        return contract_response(
            f"已生成草稿 {draft['po_no']}，请本人确认。",
            [
                step(
                    "create_draft",
                    input_summary='{"supplier_id": "暖居电器"}',
                    output_summary=output,
                )
            ],
        )

    calls = use_agent(monkeypatch, fake)
    login("B01")
    # 不点名供应商、也没有上一轮要点时，规则不接管，由 Agent 经 create_draft 生成（W8）。
    first = ask(client, "帮我生成采购单草稿")
    po_no = first["links"][0]["href"].removeprefix("/orders/")
    ask(client, "刚才那张单要审批吗？", first["session_id"])

    history = calls[1]["payload"]["history"]
    assert [set(item) for item in history] == [{"role", "content"}, {"role", "content"}]
    assert history[1]["content"] == (
        f"已生成草稿 {po_no}，请本人确认。\n\n"
        f"【上一轮工具结果要点】供应商：暖居电器（S02）；单号：{po_no}"
    )
    detail = client.get(f"{RUNS}/{first['session_id']}").json()
    assert detail["turns"][0]["reply"] == f"已生成草稿 {po_no}，请本人确认。"
