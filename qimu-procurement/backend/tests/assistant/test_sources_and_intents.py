"""W8 Step 55：来源与意图（FR1.3、FR2.2、R-12）。

模拟案例引用案例编号（KB-09 → SIM-02）；制度未收录的账期只回答不知道、不附出处（KB-11）；
「三单匹配里的发票」仍按知识回答；页面显示的出处取自工具实际返回；B01、B02 查同一家供应商按
登录身份分别得到拒绝和方案。用假的 Agent 客户端，不调用 AWS。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent_runs.facts import tool_facts
from app.assistant import service
from app.assistant.agent_client import AgentStepResult
from app.assistant.policy import POLICIES, UNKNOWN_POLICY
from app.db.session import get_session
from app.identity.service import AppUserView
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
B02 = AppUserView(user_id="B02", name="周航", role="buyer")
KB09 = "模拟灯具采购单原建议 53,600 元，减掉 10 盏单价 540 元的灯，还需要经理批吗？"


@pytest.mark.usefixtures("agent_mode")
def test_kb09_simulation_cites_case_sim02(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = use_agent(
        monkeypatch, lambda payload, session_id: contract_response("超过 50,000 元要审批。")
    )
    login("B01")
    result = ask(client, KB09)
    assert service.RULE_HEADER in calls[0]["payload"]["prompt"]
    assert [s["reference"] for s in result["sources"]] == ["SIM-02"]
    for amount in ("5,400", "48,200", "53,600"):
        assert amount in result["reply"]
    turn = client.get(f"{RUNS}/{result['session_id']}").json()["turns"][-1]
    knowledge = next(s for s in turn["steps"] if s["name"] == "procurement_knowledge")
    assert knowledge["caller"] == "rule_first"
    assert knowledge["facts"]["sources"][0]["reference"] == "SIM-02"
    assert client.get(ORDERS).json()["items"] == []


@pytest.mark.usefixtures("agent_mode")
def test_kb11_unknown_payment_terms_has_no_unrelated_source(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    cited = "不知道，请问采购部经理。依据：补货规则说明（业务需求 §6 · R-03、R-05 至 R-07）"
    policy = step("procurement_policy", input_summary='{"topic": "top_up"}')
    use_agent(monkeypatch, lambda payload, session_id: contract_response(cited, [policy]))
    login("B01")
    result = ask(client, "供应商的付款账期是多久？")
    assert result["reply"] == UNKNOWN_POLICY
    assert result["sources"] == []


def test_invoice_in_three_way_matching_is_a_knowledge_question(db_path: Any) -> None:
    with get_session() as db:
        assert service.rule_first(db, B01, "采购三单匹配里的发票是什么", None, False) is None
        unknown = service.rule_first(db, B01, "供应商的发票多久开？", None, False)
        assert unknown is not None and unknown.intent == "unknown_policy"


@pytest.mark.usefixtures("agent_mode")
def test_sources_shown_come_from_the_tools_actually_called(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    policy = step("procurement_policy", input_summary='{"topic": "top_up"}')
    use_agent(
        monkeypatch, lambda payload, session_id: contract_response("不能跨供应商凑单。", [policy])
    )
    login("B01")
    result = ask(client, "北岸布艺怎么凑单？")
    top_up = POLICIES["top_up"]
    assert result["sources"] == [{"title": top_up.title, "reference": top_up.reference}]


@pytest.mark.usefixtures("agent_mode")
def test_prompt_v6_is_selectable_but_not_the_default(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import Settings, get_settings

    assert Settings.model_fields["agent_prompt_version"].default == "v5"
    monkeypatch.setenv("QM_AGENT_PROMPT_VERSION", "v6")
    get_settings.cache_clear()
    calls = use_agent(monkeypatch, lambda payload, session_id: contract_response("好的。"))
    login("B01")
    ask(client, "北岸布艺怎么凑单？")
    assert calls[0]["payload"]["prompt_version"] == "v6"


def test_b01_and_b02_tool_facts_for_the_same_supplier(db_path: Any) -> None:
    plan = AgentStepResult(
        type="tool",
        name="replenishment_plan",
        input_summary='{"supplier_id": "青禾收纳"}',
        started_at=datetime.now(UTC),
    )
    with get_session() as db:
        (denied,) = tool_facts(db, B01, [plan])
        (allowed,) = tool_facts(db, B02, [plan])
    assert denied.facts == {"tool": "replenishment_plan", "ok": False, "code": "FORBIDDEN"}
    assert allowed.facts is not None and allowed.facts["ok"] is True
    assert allowed.facts["supplier_id"] == "S05" and allowed.facts["total_cny"] == "6015.00"
    assert {line["sku"]: line["qty"] for line in allowed.facts["lines"]} == {
        "P0501": 85,
        "P0503": 40,
    }
