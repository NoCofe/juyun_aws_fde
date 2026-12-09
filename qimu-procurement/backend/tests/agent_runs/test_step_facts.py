"""W8 Step 51a：agent_step 的发起方（caller）和必要工具事实（facts）。

迁移后两列存在；运行记录接口的步骤对象返回两项；Agent 传回的 caller、facts 一律忽略，
事实由后端按登录用户的可见范围重新查询；事实里不含令牌。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from app.agent_runs.facts import tool_facts
from app.assistant.agent_client import AgentResponse, AgentStepResult
from app.core.config import BACKEND_DIR
from app.db.session import get_engine, get_session
from app.identity.service import AppUserView
from app.mcp_gateway import server
from app.purchase.models import PurchaseOrder
from tests.assistant.test_agent_mode import (  # noqa: F401  (agent_mode 是 fixture)
    RUNS,
    agent_mode,
    ask,
    contract_response,
    step,
    use_agent,
)

B01 = AppUserView(user_id="B01", name="林岚", role="buyer")


def test_migration_adds_caller_and_facts(empty_db_url: str) -> None:
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    columns = {column["name"]: column for column in inspect(get_engine()).get_columns("agent_step")}
    assert {"caller", "facts"} <= set(columns)
    assert columns["facts"]["nullable"] is True


def test_agent_cannot_set_caller_or_facts() -> None:
    forged = step("create_draft", caller="rule_first", facts={"po_no": "QM-20261207-0009"})
    response = AgentResponse.model_validate(
        {**contract_response("好的。").model_dump(mode="json"), "steps": [forged]}
    )
    assert response.steps[0].caller == "model" and response.steps[0].facts is None


def _tool(name: str, arguments: dict[str, Any] | None = None, output: str = "{}") -> Any:
    return AgentStepResult(
        type="tool",
        name=name,
        input_summary=json.dumps(arguments or {}, ensure_ascii=False),
        output_summary=output,
        started_at=datetime.now(UTC),
    )


def test_tool_facts_for_read_tools_and_agent_drafts(db_path: Any) -> None:
    with get_session() as db:
        receipt = server._draft(db, B01, "S02")
        order = db.get(PurchaseOrder, receipt["po_no"])
        assert order is not None
        steps = [
            _tool("top_up_check", {"supplier_id": "北岸布艺", "sku": "P0104"}),
            _tool("procurement_policy", {"topic": "approval_threshold"}),
            _tool("procurement_knowledge", {"query": "什么是安全库存"}),
            _tool("pending_approvals"),
            _tool("create_draft", {"supplier_id": "S02"}, '{"created": true, "po_no": "…'),
            _tool("create_draft", {"supplier_id": "S04"}, '{"created": false, "code": "X_Y"}'),
            _tool("unknown_tool"),
        ]
        top_up, policy, knowledge, pending, created, refused, unknown = (
            step.facts for step in tool_facts(db, B01, steps, [order])
        )
    assert top_up is not None and top_up["tool"] == "top_up_check" and "eligible" in top_up
    assert policy == {
        "tool": "procurement_policy",
        "ok": True,
        "topic": "approval_threshold",
        "source": "采购审批权限表（2026 版）",
        "section": "业务需求 §6 · R-10",
    }
    assert knowledge is not None and knowledge["sources"]
    assert pending == {"tool": "pending_approvals", "ok": False, "code": "FORBIDDEN"}
    assert created is not None and created["po_no"] == receipt["po_no"]
    assert created["needs_approval"] is False and created["decision_amount_cny"] == "20712.00"
    assert refused == {"tool": "create_draft", "ok": False, "code": "X_Y"}
    assert unknown == {"tool": "unknown_tool", "ok": False, "code": "UNKNOWN_TOOL"}


@pytest.mark.usefixtures("agent_mode")
def test_run_detail_exposes_caller_and_recomputed_facts(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(payload: dict[str, Any], session_id: str) -> AgentResponse:
        token = payload["tool_token"]
        steps = [
            step("model", kind="model"),
            step(
                "replenishment_plan",
                input_summary=json.dumps({"supplier_id": "S02", "token": token}),
                output_summary="摘要被截断……",
            ),
            step("my_orders"),
        ]
        return contract_response("暖居电器合计 20,712 元。", steps)

    use_agent(monkeypatch, fake)
    login("B01")
    result = ask(client, "暖居电器今天要订多少？")
    detail = client.get(f"{RUNS}/{result['session_id']}").json()
    steps = detail["turns"][0]["steps"]
    assert all(s["caller"] == "model" for s in steps)
    model, plan, orders, guard_step = steps
    assert model["facts"] is None and guard_step["facts"] is None
    assert plan["facts"]["tool"] == "replenishment_plan" and plan["facts"]["ok"] is True
    assert plan["facts"]["total_cny"] == "20712.00" and plan["facts"]["needs_approval"] is False
    assert orders["facts"] == {"tool": "my_orders", "ok": True, "orders": []}
    assert "qm_mcp_v1" not in json.dumps(detail, ensure_ascii=False)
