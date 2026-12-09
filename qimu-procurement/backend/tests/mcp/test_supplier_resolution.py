"""Step 35：供应商参数接受编号或名称；不存在返回 NOT_FOUND，不归本人才返回 FORBIDDEN；
procurement_policy 开放全部制度主题（FR1.2、FR1.7、FR4.1）。"""

from __future__ import annotations

import typing
from typing import Any

import anyio
import pytest

from app.assistant.policy import POLICIES
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_session
from app.mcp_gateway import server
from app.mcp_gateway.suppliers import resolve_supplier_id
from tests.mcp.test_agent_tools import agent_token
from tests.mcp_gateway.test_mcp import data, http_session, login, sdk_session


@pytest.fixture
def enabled(monkeypatch: pytest.MonkeyPatch, db_path: Any) -> None:
    monkeypatch.setenv("QM_MCP_SIGNING_KEY", "test-signing-key-" * 4)
    get_settings.cache_clear()


def error_text(result: Any) -> str:
    assert result.isError
    return " ".join(getattr(block, "text", "") for block in result.content)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("S01", "S01"),
        ("s01", "S01"),
        ("北岸布艺", "S01"),
        (" 北岸 布艺 ", "S01"),
        ("暖居电器（S02）", "S02"),
    ],
)
def test_resolve_supplier_accepts_id_or_name(db_path: Any, value: str, expected: str) -> None:
    with get_session() as db:
        assert resolve_supplier_id(db, value) == expected


@pytest.mark.parametrize("value", ["S99", "不存在的供应商", "S01 和 S02"])
def test_resolve_supplier_unknown_or_ambiguous_is_not_found(db_path: Any, value: str) -> None:
    with get_session() as db, pytest.raises(AppError) as err:
        resolve_supplier_id(db, value)
    assert err.value.code == "NOT_FOUND" and "replenishment_overview" in err.value.message


def test_policy_topics_match_all_policies() -> None:
    assert set(typing.get_args(server.PolicyTopic)) == set(POLICIES)


def test_tools_accept_supplier_names_and_separate_not_found_from_forbidden(
    enabled: None,
) -> None:
    async def scenario() -> None:
        async with http_session() as http:
            phase1 = await login(http, "B01")
            async with sdk_session(agent_token(phase1, may_draft=True)) as client:
                by_name = data(
                    await client.call_tool("replenishment_plan", {"supplier_id": "北岸布艺"})
                )
                by_id = data(await client.call_tool("replenishment_plan", {"supplier_id": "S01"}))
                assert by_name == by_id and by_name["supplier_id"] == "S01"

                top_up = data(
                    await client.call_tool(
                        "top_up_check", {"supplier_id": "明光灯饰", "sku": "P0405"}
                    )
                )
                assert top_up["supplier_id"] == "S04" and top_up["eligible"] is False

                missing = error_text(
                    await client.call_tool("replenishment_plan", {"supplier_id": "不存在的供应商"})
                )
                assert "NOT_FOUND:" in missing and "replenishment_overview" in missing
                assert "FORBIDDEN" not in missing
                missing_draft = error_text(
                    await client.call_tool("create_draft", {"supplier_id": "S99"})
                )
                assert "NOT_FOUND:" in missing_draft

                other = error_text(
                    await client.call_tool("replenishment_plan", {"supplier_id": "青禾收纳"})
                )
                assert "FORBIDDEN:" in other and "青禾收纳" not in other
                other_top_up = error_text(
                    await client.call_tool(
                        "top_up_check", {"supplier_id": "青禾收纳", "sku": "P0501"}
                    )
                )
                assert "FORBIDDEN:" in other_top_up

                draft = data(await client.call_tool("create_draft", {"supplier_id": "暖居电器"}))
                assert draft["created"] is True and draft["supplier_id"] == "S02"

                for topic in POLICIES:
                    policy = data(await client.call_tool("procurement_policy", {"topic": topic}))
                    assert policy["answer"] == POLICIES[topic].reply

    anyio.run(scenario)
