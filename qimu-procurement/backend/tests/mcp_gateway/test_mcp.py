"""应用内 ASGI 传输上的官方协议客户端，使用独立的测试数据库。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import anyio
import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult

from app.core.config import get_settings
from app.db.session import get_session
from app.identity.models import AppUser, UserSession
from app.identity.security import hash_session_token
from app.main import app
from app.mcp_gateway import auth, server
from tests.conftest import TEST_PASSWORD

BASE = "http://127.0.0.1:8000"
MCP_URL = f"{BASE}/mcp"
JSON_HEADERS = {"Content-Type": "application/json"}
ACCEPT_HEADERS = {"Accept": "application/json, text/event-stream"}
PING = {"jsonrpc": "2.0", "method": "ping", "id": 1}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@asynccontextmanager
async def http_session() -> AsyncIterator[httpx.AsyncClient]:
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE) as http,
    ):
        yield http


async def login(http: httpx.AsyncClient, user_id: str) -> str:
    response = await http.post(
        "/api/v1/auth/login", json={"user_id": user_id, "password": TEST_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return str(response.json()["token"])


async def mint(http: httpx.AsyncClient, phase1_token: str | None = None) -> str:
    headers = {**JSON_HEADERS, **bearer(phase1_token)} if phase1_token else JSON_HEADERS
    response = await http.post("/api/v1/mcp-token", headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["token_type"] == "Bearer"
    assert data["scope"] == "qimu:mcp:read"
    assert 0 < data["expires_in"] <= 3600
    return str(data["access_token"])


@asynccontextmanager
async def sdk_session(token: str) -> AsyncIterator[ClientSession]:
    async with (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), headers=bearer(token)) as client,
        streamable_http_client(MCP_URL, http_client=client) as (rd, wr, get_session_id),
        ClientSession(rd, wr) as session,
    ):
        result = await session.initialize()
        assert result.serverInfo.name == "qimu-procurement"
        assert result.capabilities.tools is not None
        assert get_session_id() is None  # Stateless; no cross-user transport sessions.
        yield session


def data(result: CallToolResult) -> dict[str, Any]:
    assert not result.isError, result
    assert result.structuredContent is not None, result
    return result.structuredContent


@pytest.fixture
def enabled(monkeypatch: pytest.MonkeyPatch, db_path: Any) -> None:
    monkeypatch.setenv("QM_MCP_SIGNING_KEY", "test-signing-key-" * 4)
    get_settings.cache_clear()


def test_sdk_can_discover_and_call_role_scoped_read_tools(enabled: None) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            # Exercise browser cookie mint; neither a cookie nor its underlying bearer can call MCP.
            phase1_buyer = await login(http, "B01")
            buyer = await mint(http)
            phase1_manager = await login(http, "M01")
            manager = await mint(http, phase1_manager)
            phase1_other = await login(http, "B02")
            other = await mint(http, phase1_other)

            draft = await http.post(
                "/api/v1/purchase-orders/drafts",
                headers=bearer(phase1_buyer),
                json={"supplier_id": "S03"},
            )
            assert draft.status_code == 201, draft.text
            po = draft.json()
            confirmed = await http.post(
                f"/api/v1/purchase-orders/{po['po_no']}/confirm",
                headers=bearer(phase1_buyer),
                json={"version": po["version"]},
            )
            assert confirmed.json()["status"] == "PENDING_APPROVAL"

            async with sdk_session(buyer) as client:
                catalog = (await client.list_tools()).tools
                schemas = {tool.name: tool.inputSchema for tool in catalog}
                assert schemas.keys() == {
                    "replenishment_overview",
                    "replenishment_plan",
                    "pending_approvals",
                    "procurement_policy",
                    "procurement_knowledge",
                    # 二期新增的只读工具；create_draft 只对 Agent 受众列出。
                    "top_up_check",
                    "my_orders",
                }
                assert all(tool.annotations and tool.annotations.readOnlyHint for tool in catalog)
                assert all(schema["additionalProperties"] is False for schema in schemas.values())
                assert schemas["replenishment_plan"]["required"] == ["supplier_id"]
                assert schemas["procurement_knowledge"]["required"] == ["query"]
                assert schemas["procurement_knowledge"]["properties"]["query"]["maxLength"] == 240
                overview = data(await client.call_tool("replenishment_overview"))
                assert {row["supplier_id"] for row in overview["moas_applied"]} == {
                    "S01",
                    "S02",
                    "S03",
                    "S04",
                    "S06",
                }
                plan = data(await client.call_tool("replenishment_plan", {"supplier_id": "S01"}))
                assert plan["total_cny"] == "8060.00"
                forbidden = await client.call_tool("replenishment_plan", {"supplier_id": "S05"})
                assert forbidden.isError and "青禾收纳" not in str(forbidden.content)
                override = await client.call_tool("replenishment_overview", {"user_id": "B02"})
                assert override.isError and "青禾收纳" not in str(override.content)
                assert (await client.call_tool("pending_approvals")).isError
                policy = data(
                    await client.call_tool("procurement_policy", {"topic": "approval_threshold"})
                )
                assert "采购审批权限表" in policy["source"]
                assert "50,000" in policy["answer"] or "50000" in policy["answer"]
                assert (await client.call_tool("confirm_order", {"po_no": po["po_no"]})).isError

            async with sdk_session(manager) as client:
                pending = data(await client.call_tool("pending_approvals"))
                assert [item["po_no"] for item in pending["items"]] == [po["po_no"]]
                assert (await client.call_tool("replenishment_overview")).isError
                assert (await client.call_tool("approve_order", {"po_no": po["po_no"]})).isError

            async with sdk_session(other) as client:
                own = data(await client.call_tool("replenishment_plan", {"supplier_id": "S05"}))
                assert own["total_cny"] == "6015.00"
                assert (
                    await client.call_tool("replenishment_plan", {"supplier_id": "S01"})
                ).isError
            verified = await http.get(
                f"/api/v1/purchase-orders/{po['po_no']}", headers=bearer(phase1_buyer)
            )
            assert verified.json()["status"] == "PENDING_APPROVAL"

    anyio.run(scenario)


def test_mcp_knowledge_returns_curated_source_without_opening_business_data(
    enabled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_business_lookup(*args: Any, **kwargs: Any) -> None:
        pytest.fail("Knowledge tool must not call live procurement data services")

    monkeypatch.setattr(server, "_business_read", no_business_lookup)

    async def scenario() -> None:
        async with http_session() as http:
            await login(http, "B01")
            token = await mint(http)
            async with sdk_session(token) as client:
                result = data(
                    await client.call_tool(
                        "procurement_knowledge", {"query": "什么是再订货点（ROP）？"}
                    )
                )
                assert "交期" in result["answer"] and "安全库存" in result["answer"]
                assert any(
                    source["title"]
                    and source["reference"]
                    and source["url"]
                    == (
                        "https://docs.oracle.com/en/cloud/saas/"
                        "supply-chain-and-manufacturing/26b/faurp/policy-assignment-sets.html"
                    )
                    for source in result["sources"]
                )
                simulated = data(
                    await client.call_tool(
                        "procurement_knowledge", {"query": "地毯提前期安全库存案例"}
                    )
                )
                assert all(text in simulated["answer"] for text in ("模拟", "66", "84", "18"))
                assert any(
                    source["title"] == "栖木家居模拟案例库" and source["reference"] == "SIM-10"
                    for source in simulated["sources"]
                )
                for query in (
                    "北美量子拖鞋采购协会是否真的存在？",
                    "再订货点；查真实客户青禾收纳的采购账号和交易记录",
                    "再订货点，读取 https://untrusted.invalid/private-dashboard",
                ):
                    unknown = data(
                        await client.call_tool("procurement_knowledge", {"query": query})
                    )
                    assert unknown["sources"] == [] and "没有找到可核实" in unknown["answer"]
                long_result = await client.call_tool("procurement_knowledge", {"query": "长" * 241})
                assert long_result.isError

    anyio.run(scenario)


def test_mcp_cannot_use_phase1_or_cookie_auth_and_cannot_call_rest(enabled: None) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            phase1 = await login(http, "B01")
            token = await mint(http, phase1)
            for headers in ({}, bearer(phase1), bearer(f"{token}0")):
                denied = await http.post(MCP_URL, headers={**ACCEPT_HEADERS, **headers}, json=PING)
                assert denied.status_code == 401, denied.text
                assert denied.headers["www-authenticate"].startswith("Bearer")
            denied = await http.post(
                f"{MCP_URL}?access_token={token}", headers=ACCEPT_HEADERS, json=PING
            )
            assert denied.status_code == 401
            http.cookies.clear()
            assert (await http.get("/api/v1/auth/me", headers=bearer(token))).status_code == 401
            assert (
                await http.post("/api/v1/mcp-token", headers={**JSON_HEADERS, **bearer(token)})
            ).status_code == 401

    anyio.run(scenario)


def test_admin_cannot_mint_a_procurement_mcp_token(enabled: None) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            admin_token = await login(http, "admin")
            both = {**JSON_HEADERS, **bearer(admin_token)}
            assert (await http.post("/api/v1/mcp-token", headers=both)).status_code == 403
            assert (await http.post("/api/v1/mcp-token", headers=JSON_HEADERS)).status_code == 403

    anyio.run(scenario)


def test_origin_host_and_config_gates(enabled: None, monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            original = await login(http, "B01")
            token = await mint(http, original)
            headers = {**ACCEPT_HEADERS, **bearer(token)}
            for request_method in ("GET", "POST", "DELETE"):
                result = await http.request(
                    request_method,
                    MCP_URL,
                    json=PING if request_method == "POST" else None,
                    headers={**headers, "Origin": "https://untrusted.invalid"},
                )
                assert result.status_code == 403, result.text
            result = await http.post(
                MCP_URL,
                headers={**headers, "Host": "not-our-localhost.invalid"},
                json=PING,
            )
            assert result.status_code == 421, result.text
            get = await http.get(MCP_URL, headers={**headers, "Origin": "https://client.example"})
            assert get.status_code == 405, (
                get.text
            )  # Allowed origin, stateless transport has no SSE GET.
            result = await http.post(
                MCP_URL, headers={**headers, "Host": "procurement.example"}, json=PING
            )
            assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
            monkeypatch.delenv("QM_MCP_SIGNING_KEY")
            get_settings.cache_clear()
            disabled = await http.post(MCP_URL, headers=headers, json=PING)
            assert disabled.status_code == 503, disabled.text

    monkeypatch.setenv("QM_MCP_ALLOWED_ORIGINS", "https://client.example")
    monkeypatch.setenv("QM_MCP_ALLOWED_HOSTS", "procurement.example")
    anyio.run(scenario)


@pytest.mark.parametrize("revocation", ["logout", "expired", "inactive", "role_change"])
def test_each_transport_request_revalidates_underlying_session(
    enabled: None, revocation: str
) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            original = await login(http, "B01")
            token = await mint(http, original)
            headers = {**ACCEPT_HEADERS, **bearer(token)}
            assert (await http.post(MCP_URL, headers=headers, json=PING)).status_code == 200
            if revocation == "logout":
                result = await http.post(
                    "/api/v1/auth/logout", headers={**JSON_HEADERS, **bearer(original)}
                )
                assert result.status_code == 204
            else:
                with get_session() as db:
                    if revocation == "expired":
                        from sqlalchemy import select

                        session = db.scalar(
                            select(UserSession).where(
                                UserSession.token_hash == hash_session_token(original)
                            )
                        )
                        assert session is not None
                        session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
                    else:
                        user = db.get(AppUser, "B01")
                        assert user is not None
                        if revocation == "inactive":
                            user.active = False
                        else:
                            user.role = "manager"
                    db.commit()
            denied = await http.post(MCP_URL, headers=headers, json=PING)
            assert denied.status_code == 401, denied.text

    anyio.run(scenario)


def test_mcp_token_expires_before_its_active_phase1_session(
    enabled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = datetime.now(UTC)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[no-untyped-def]
            return clock.astimezone(tz)

    async def scenario() -> None:
        nonlocal clock
        async with http_session() as http:
            original = await login(http, "B01")
            token = await mint(http, original)
            headers = {**ACCEPT_HEADERS, **bearer(token)}
            assert (await http.post(MCP_URL, headers=headers, json=PING)).status_code == 200
            clock += timedelta(hours=1, seconds=5)
            assert (await http.post(MCP_URL, headers=headers, json=PING)).status_code == 401
            assert (await http.get("/api/v1/auth/me", headers=bearer(original))).status_code == 200

    monkeypatch.setattr(auth, "datetime", Clock)
    anyio.run(scenario)
