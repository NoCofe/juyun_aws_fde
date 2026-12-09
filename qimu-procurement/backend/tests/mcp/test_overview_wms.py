"""W8 Step 53：今日总览投影关联订单状态和未录行数；状态守卫按同一张单核对（F-11、R-06、R-14）。

北岸布艺的单 12-07 已提交、12-08 06:00 重新同步后，WMS 分别录入 0、1、3 行：今天都不再建议
北岸布艺；关联订单依次是已提交还有 3 行未录、已提交还有 2 行未录、已入 WMS。总览不给本人旧单
的金额。守卫能认出单号和状态分在不同列表行的写法。
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import anyio
import pytest
from sqlalchemy.orm import Session

from app.agent_runs.facts import tool_facts
from app.assistant import guard
from app.assistant.agent_client import AgentStepResult
from app.core.config import get_settings
from app.db.session import get_session
from app.identity.service import AppUserView
from app.masterdata import service as masterdata
from app.mcp_gateway import server
from app.mcp_gateway.overview import overview_facts, today_overview
from app.purchase import service as purchase
from tests.mcp_gateway.test_mcp import data, http_session, login, mint, sdk_session

B01 = AppUserView(user_id="B01", name="林岚", role="buyer")
NEXT_SYNC = datetime.fromisoformat("2026-12-08T06:00:00+08:00")
S01_SKUS = ("P0101", "P0103", "P0102")


def submitted_s01(db: Session, wms_lines: int) -> str:
    """北岸布艺草稿 → 本人确认（已提交）→ 次日同步 → WMS 录入前 wms_lines 行。"""
    draft = server._draft(db, B01, "S01")
    order = purchase.confirm_order(db, B01, draft["po_no"], 1)
    quantities = {line.sku: line.qty for line in order.lines}
    masterdata.set_sync_time(db, NEXT_SYNC)
    purchase.void_stale_drafts(db, NEXT_SYNC, "B01")
    for sku in S01_SKUS[:wms_lines]:
        masterdata.insert_wms_po_line(db, sku=sku, qty=quantities[sku], source_ref=order.po_no)
    purchase.refresh_in_wms_status(db, "B01")
    db.commit()
    return order.po_no


def s01_status(data: dict[str, Any]) -> dict[str, Any]:
    status: dict[str, Any] = next(
        row for row in data["supplier_status"] if row["supplier_id"] == "S01"
    )
    return status


@pytest.mark.parametrize(
    ("entered", "status", "pending", "phrase"),
    [
        (0, "SUBMITTED", 3, "还有 3 行未录入 WMS"),
        (1, "SUBMITTED", 2, "还有 2 行未录入 WMS"),
        (3, "IN_WMS", 0, "已全部录入 WMS"),
    ],
)
def test_overview_projects_linked_order_status_and_wms_lines(
    db_path: Any, entered: int, status: str, pending: int, phrase: str
) -> None:
    with get_session() as db:
        po_no = submitted_s01(db, entered)
        result = today_overview(db, B01)
        facts = overview_facts(result)

    row = s01_status(result)
    assert row["suggested"] is False and phrase in row["reason"]
    assert row["linked_orders"] == [
        {
            "po_no": po_no,
            "status": status,
            "status_text": {"SUBMITTED": "已提交", "IN_WMS": "已入 WMS"}[status],
            "wms_unentered_lines": pending,
        }
    ]
    assert "S01" not in {item["supplier_id"] for item in result["suppliers"]}
    # 其他供应商的今日建议不变（AC-15、AC-18、AC-23）。
    assert {item["supplier_id"] for item in result["suppliers"]} == {"S02", "S03", "S04", "S06"}
    reminders = [(item["po_no"], item["wms_unentered_lines"]) for item in result["wms_reminders"]]
    assert reminders == ([] if status == "IN_WMS" else [(po_no, pending)])

    fact_row = next(item for item in facts["suppliers"] if item["supplier_id"] == "S01")
    assert fact_row["linked_orders"] == [
        {"po_no": po_no, "status": status, "wms_unentered_lines": pending}
    ]
    assert "total_cny" not in fact_row
    # 本人旧单的金额（8,060）不在总览里出现，避免被当成今天的建议再说一遍。
    assert "8060" not in json.dumps(facts, ensure_ascii=False)
    s02 = next(item for item in facts["suppliers"] if item["supplier_id"] == "S02")
    assert s02["suggested"] is True and s02["total_cny"] == "20712.00"


def test_overview_tool_returns_the_projection(
    monkeypatch: pytest.MonkeyPatch, db_path: Any
) -> None:
    monkeypatch.setenv("QM_MCP_SIGNING_KEY", "test-signing-key-" * 4)
    get_settings.cache_clear()
    with get_session() as db:
        po_no = submitted_s01(db, 1)

    async def scenario() -> None:
        async with http_session() as http:
            token = await mint(http, await login(http, "B01"))
            async with sdk_session(token) as client:
                overview = data(await client.call_tool("replenishment_overview"))
        row = s01_status(overview)
        assert row["linked_orders"][0]["po_no"] == po_no
        assert row["linked_orders"][0]["wms_unentered_lines"] == 2
        assert overview["wms_reminders"][0]["po_no"] == po_no

    anyio.run(scenario)


def test_overview_facts_are_recorded_for_the_tool_step(db_path: Any) -> None:
    with get_session() as db:
        po_no = submitted_s01(db, 3)
        overview = AgentStepResult(type="tool", name="replenishment_overview", started_at=NEXT_SYNC)
        (recorded,) = tool_facts(db, B01, [overview])
    assert recorded.facts is not None and recorded.facts["tool"] == "replenishment_overview"
    row = next(item for item in recorded.facts["suppliers"] if item["supplier_id"] == "S01")
    assert row["linked_orders"][0] == {"po_no": po_no, "status": "IN_WMS", "wms_unentered_lines": 0}


def test_status_guard_reads_list_items_by_the_same_order(db_path: Any) -> None:
    with get_session() as db:
        po_no = submitted_s01(db, 3)
        listed = (
            f"北岸布艺今天不用补。\n- 单号：{po_no}\n- 状态：已入 WMS\n暖居电器合计 20,712.00 元。"
        )
        kept = guard.check_reply(db, B01, listed, {po_no})
        assert kept.reply == listed and not kept.refused
        named = guard.check_reply(db, B01, "北岸布艺的原单已入 WMS，在途已计入。", {po_no})
        assert not named.refused


def test_status_guard_fixes_a_wrong_status_with_the_real_one(db_path: Any) -> None:
    with get_session() as db:
        po_no = submitted_s01(db, 1)
        wrong = f"单号：{po_no}\n状态：已入 WMS\n"
        fixed = guard.check_reply(db, B01, wrong, {po_no})
        assert fixed.refused
        assert fixed.reply == (
            f"单号：{po_no}\n{po_no}（北岸布艺）当前状态：已提交，还有 2 行未录入 WMS。\n"
        )
        right = f"单号：{po_no}\n状态：已提交，还有 2 行没录入 WMS。"
        assert guard.check_reply(db, B01, right, {po_no}).reply == right
        # 空行之后是另一段，不往前借单号；这句没有对象，按没有依据处理。
        orphan = f"单号：{po_no}\n\n已入 WMS。"
        assert guard.NO_SUBMIT in guard.check_reply(db, B01, orphan, {po_no}).reply
