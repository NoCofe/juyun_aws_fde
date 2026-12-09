"""二期 Agent 受众的 MCP 工具（FR1.2、FR1.3、FR1.6、FR5.1）。

create_draft 双重把关、身份范围、新增只读工具和结构化日志。
"""

from __future__ import annotations

import base64
import json
import logging
import time
from typing import Any

import anyio
import httpx
import pytest

from app.core.config import get_settings
from app.db.session import get_session
from app.mcp_gateway import auth
from tests.mcp_gateway.test_mcp import (
    ACCEPT_HEADERS,
    JSON_HEADERS,
    MCP_URL,
    PING,
    bearer,
    data,
    http_session,
    login,
    mint,
    sdk_session,
)

READ_TOOLS = {
    "replenishment_overview",
    "replenishment_plan",
    "pending_approvals",
    "procurement_policy",
    "procurement_knowledge",
    "top_up_check",
    "my_orders",
}


@pytest.fixture
def enabled(monkeypatch: pytest.MonkeyPatch, db_path: Any) -> None:
    monkeypatch.setenv("QM_MCP_SIGNING_KEY", "test-signing-key-" * 4)
    get_settings.cache_clear()


def agent_token(phase1_token: str, may_draft: bool) -> str:
    with get_session() as db:
        session = auth.session_for_token(db, phase1_token)
        assert session is not None
        return auth.issue_agent_token(db, session, may_draft)


async def my_order_numbers(http: httpx.AsyncClient, phase1: str) -> list[str]:
    response = await http.get("/api/v1/purchase-orders", headers=bearer(phase1))
    assert response.status_code == 200, response.text
    return [item["po_no"] for item in response.json()["items"]]


def test_read_token_cannot_see_or_call_create_draft(enabled: None) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            phase1 = await login(http, "B01")
            token = await mint(http, phase1)
            async with sdk_session(token) as client:
                names = {tool.name for tool in (await client.list_tools()).tools}
                assert names == READ_TOOLS
                refused = await client.call_tool("create_draft", {"supplier_id": "S03"})
                assert refused.isError
            assert await my_order_numbers(http, phase1) == []

    anyio.run(scenario)


def test_agent_token_without_may_draft_is_refused_and_creates_nothing(enabled: None) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            phase1 = await login(http, "B01")
            async with sdk_session(agent_token(phase1, may_draft=False)) as client:
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                assert set(tools) == READ_TOOLS | {"create_draft"}
                annotations = tools["create_draft"].annotations
                assert annotations is not None and annotations.readOnlyHint is False
                refused = data(await client.call_tool("create_draft", {"supplier_id": "S03"}))
                assert refused["created"] is False
                assert refused["code"] == "DRAFT_NOT_ALLOWED"
            assert await my_order_numbers(http, phase1) == []

    anyio.run(scenario)


def test_agent_token_with_may_draft_creates_one_unsubmitted_draft(enabled: None) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            phase1 = await login(http, "B01")
            async with sdk_session(agent_token(phase1, may_draft=True)) as client:
                draft = data(await client.call_tool("create_draft", {"supplier_id": "S03"}))
                assert draft["created"] is True and draft["status"] == "DRAFT"
                assert draft["confirm_url"] == f"/orders/{draft['po_no']}"
                assert draft["needs_approval"] is True
                assert draft["lines"] and draft["total_cny"] == draft["decision_amount_cny"]
                # 确认、提交、审批类工具不存在。
                assert (await client.call_tool("confirm_order", {"po_no": draft["po_no"]})).isError
                orders = data(await client.call_tool("my_orders"))
                assert [item["po_no"] for item in orders["items"]] == [draft["po_no"]]
                assert orders["items"][0]["status"] == "DRAFT"
            assert await my_order_numbers(http, phase1) == [draft["po_no"]]
            admin = await login(http, "admin")
            audit = await http.get(
                "/api/v1/audit", params={"po_no": draft["po_no"]}, headers=bearer(admin)
            )
            assert [item["action"] for item in audit.json()["items"]] == ["GENERATED"]

    anyio.run(scenario)


def test_agent_token_is_scoped_to_the_signed_in_buyer(enabled: None) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            phase1 = await login(http, "B01")
            async with sdk_session(agent_token(phase1, may_draft=True)) as client:
                plan = await client.call_tool("replenishment_plan", {"supplier_id": "S05"})
                assert plan.isError and "青禾收纳" not in str(plan.content)
                draft = await client.call_tool("create_draft", {"supplier_id": "S05"})
                assert draft.isError and "青禾收纳" not in str(draft.content)
                spoof = await client.call_tool("my_orders", {"user_id": "B02"})
                assert spoof.isError
                top_up = await client.call_tool(
                    "top_up_check", {"supplier_id": "S05", "sku": "P0501"}
                )
                assert top_up.isError
            other = await login(http, "B02")
            assert await my_order_numbers(http, other) == []

    anyio.run(scenario)


def test_agent_token_stops_working_after_logout(enabled: None) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            phase1 = await login(http, "B01")
            token = agent_token(phase1, may_draft=True)
            headers = {**ACCEPT_HEADERS, **bearer(token)}
            assert (await http.post(MCP_URL, headers=headers, json=PING)).status_code == 200
            logout = await http.post(
                "/api/v1/auth/logout", headers={**JSON_HEADERS, **bearer(phase1)}
            )
            assert logout.status_code == 204
            assert (await http.post(MCP_URL, headers=headers, json=PING)).status_code == 401
            # Agent 令牌也不能当作一期会话或换取只读令牌。
            assert (await http.get("/api/v1/auth/me", headers=bearer(token))).status_code == 401

    anyio.run(scenario)


def test_agent_token_lifetime_is_at_most_five_minutes(enabled: None) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            phase1 = await login(http, "B01")
            token = agent_token(phase1, may_draft=False)
            payload = token.split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
            assert claims["aud"] == "qimu:mcp:agent" and claims["may_draft"] is False
            assert 0 < claims["exp"] - time.time() <= auth.AGENT_MAX_SECONDS

    anyio.run(scenario)


def test_manager_agent_token_never_allows_drafts(enabled: None) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            phase1 = await login(http, "M01")
            async with sdk_session(agent_token(phase1, may_draft=True)) as client:
                refused = data(await client.call_tool("create_draft", {"supplier_id": "S03"}))
                assert refused["created"] is False
                assert (await client.call_tool("my_orders")).isError
                assert data(await client.call_tool("pending_approvals"))["items"] == []

    anyio.run(scenario)


def test_top_up_check_and_my_orders_return_phase1_results(
    enabled: None, caplog: pytest.LogCaptureFixture
) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            phase1 = await login(http, "B01")
            token = await mint(http, phase1)
            async with sdk_session(token) as client:
                discontinued = data(
                    await client.call_tool("top_up_check", {"supplier_id": "S04", "sku": "P0405"})
                )
                assert discontinued["eligible"] is False
                assert discontinued["reason"] == "DISCONTINUED_PRODUCT"
                assert "停产" in discontinued["reason_text"]
                top_up_skus = []
                for supplier in ("S01", "S02", "S03", "S06"):
                    plan = data(
                        await client.call_tool("replenishment_plan", {"supplier_id": supplier})
                    )
                    top_up_skus += [
                        (supplier, line["sku"])
                        for line in plan["lines"]
                        if line["line_type"] == "TOP_UP"
                    ]
                assert top_up_skus
                supplier, sku = top_up_skus[0]
                eligible = data(
                    await client.call_tool("top_up_check", {"supplier_id": supplier, "sku": sku})
                )
                assert eligible["eligible"] is True and eligible["reason"] is None
                orders = data(await client.call_tool("my_orders"))
                assert orders == {"items": [], "wms_reminders": []}

    with caplog.at_level(logging.INFO, logger="app.mcp_gateway.server"):
        anyio.run(scenario)
    calls = [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == "app.mcp_gateway.server"
    ]
    top_up_calls = [call for call in calls if call["tool"] == "top_up_check"]
    assert len(top_up_calls) == 2
    assert all(call["role"] == "buyer" and call["result"] == "ok" for call in top_up_calls)
    fields = {"event", "tool", "role", "audience", "duration_ms", "result"}
    assert calls and all(set(call) == fields for call in calls)
    assert "P0405" not in caplog.text and "qm_mcp_v1" not in caplog.text
