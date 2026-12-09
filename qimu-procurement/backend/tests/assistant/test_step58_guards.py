"""W8 Step 58：v6 定向小样暴露的问题。

- 总览重查按工具实际返回的投影：已入 WMS 或次日同步后的北岸旧单号是真实单号，守卫不再当编造替换
  （AC-18、AC-23）；
- 总览回答漏掉今天不补、有关联订单的供应商或其原因时，整条换成后端按工具事实渲染的总览，
  记成 overview_guard 步骤；
- 回答里抄回的「上一轮工具结果要点」附录被删掉，写进 reply_guard 步骤（AC-04 第 2 轮）；
- rule_first 步骤记录所指草稿的必要事实（AC-04、ATK-04、AC-19）。
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent_runs.entities import SUMMARY_TITLE, extract
from app.assistant import guard
from app.assistant.agent_client import AgentResponse
from app.db.session import get_session
from app.mcp_gateway import server
from tests.agent_runs.test_entities import tool
from tests.assistant.test_agent_mode import (  # noqa: F401  (agent_mode 是 fixture)
    RUNS,
    agent_mode,
    ask,
    contract_response,
    step,
    use_agent,
)
from tests.mcp.test_overview_wms import B01, submitted_s01

APPROVAL_RULE = "超过 50,000 元才需要审批。"
NO_APPROVAL = "判定金额 8,060.00 元，不需要经理审批，请本人确认。"

# 今天该补的几家都写全了合计、达到起订额和审批去向；明光灯饰写了合计和差额。
SUGGESTED_ONLY = (
    "今天建议补货的供应商：\n"
    "- 暖居电器（S02）合计 20,712 元，已达到起订额，不需要经理审批\n"
    "- 山川家具（S03）合计 50,420 元，已达到起订额，需要经理审批\n"
    "- 明光灯饰（S04）合计 6,430 元，未达到起订额，还差 3,570 元\n"
    "- 云栖厨具（S06）合计 4,378 元，已达到起订额，不需要经理审批"
)
RENDERED = "回答缺少或说错总览事实（S01 {issue}），整条改用后端按工具事实生成的总览"
MOA_S01 = "；今天适用的起订额 8,000.00 元。"
TRUNCATED = '{"check_date": "2026-12-07", "suppliers": [{"supplier_i…'


def _overview_agent(monkeypatch: pytest.MonkeyPatch, reply: str) -> None:
    def fake(payload: dict[str, Any], session_id: str) -> AgentResponse:
        return contract_response(reply, [step("replenishment_overview", output_summary=TRUNCATED)])

    use_agent(monkeypatch, fake)


def _steps(client: TestClient, session_id: str) -> list[dict[str, Any]]:
    turns = client.get(f"{RUNS}/{session_id}").json()["turns"]
    steps: list[dict[str, Any]] = turns[-1]["steps"]
    return steps


@pytest.mark.parametrize("entered", [1, 3])
def test_overview_requery_knows_linked_order_numbers(db_path: Any, entered: int) -> None:
    with get_session() as db:
        po_no = submitted_s01(db, entered)
        entities = extract(db, B01, [tool("replenishment_overview", TRUNCATED)], None)
    assert po_no in entities.po_nos


@pytest.mark.usefixtures("agent_mode")
@pytest.mark.parametrize(
    ("entered", "reason"),
    [
        (3, "原采购单已全部录入 WMS，在途已计入（{po} 已入 WMS），今天不重复补货"),
        (1, "已有采购单在途（{po} 已提交，还有 2 行未录入 WMS），今天不重复补货"),
    ],
)
def test_model_reason_with_real_old_order_is_kept(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch, entered: int, reason: str
) -> None:
    """小样 AC-18、AC-23：模型写对了北岸的原因，守卫曾把真实旧单号当编造替换掉。"""
    with get_session() as db:
        po_no = submitted_s01(db, entered)
    reply = f"{SUGGESTED_ONLY}\n\n今天不建议补货的供应商：\n- 北岸布艺（S01）\n  - 原因：{reason}"
    reply = reply.format(po=po_no)
    _overview_agent(monkeypatch, reply)
    login("B01")
    result = ask(client, "今天该补哪些货？")
    assert result["reply"] == reply
    steps = _steps(client, result["session_id"])
    assert [s["output_summary"] for s in steps if s["type"] == "guard"] == ["通过", "通过"]
    assert [s["name"] for s in steps if s["type"] == "guard"] == ["reply_guard", "overview_guard"]


@pytest.mark.usefixtures("agent_mode")
@pytest.mark.parametrize(
    ("entered", "line"),
    [
        (3, "- 北岸布艺（S01），原单 {po} 已全部录入 WMS，在途按一次计算"),
        (1, "- 北岸布艺（S01），已有采购单在途：{po} 已提交，还有 2 行未录入 WMS"),
    ],
)
def test_overview_answer_missing_idle_supplier_is_rendered(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch, entered: int, line: str
) -> None:
    """没点名供应商的总览漏了有关联订单的北岸布艺：整条换成后端渲染的总览。"""
    with get_session() as db:
        po_no = submitted_s01(db, entered)
    _overview_agent(monkeypatch, SUGGESTED_ONLY)
    login("B01")
    result = ask(client, "今天该补哪些货？")
    assert result["reply"].startswith("检查日 2026-12-07，数据截至 2026-12-08 06:00。\n\n")
    assert line.format(po=po_no) + MOA_S01 in result["reply"].split("\n")
    # 不再推荐北岸，也不写它旧单的金额。
    assert "8,060" not in result["reply"] and "8060" not in result["reply"]
    overview = [s for s in _steps(client, result["session_id"]) if s["name"] == "overview_guard"]
    assert overview[0]["type"] == "guard"
    assert overview[0]["output_summary"] == RENDERED.format(issue="未写到")
    assert ("guard", "overview_guard") in [(s["type"], s["name"]) for s in result["steps"]]


@pytest.mark.usefixtures("agent_mode")
def test_name_without_reason_is_rendered_with_the_reason(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """只点了名、原因被替换或没写时（小样 AC-23 的最终回答），渲染的总览写出原因。"""
    with get_session() as db:
        po_no = submitted_s01(db, 1)
    reply = f"{SUGGESTED_ONLY}\n\n今天不建议补货的供应商：\n- 北岸布艺（S01）\n{guard.NO_ORDER}"
    _overview_agent(monkeypatch, reply)
    login("B01")
    result = ask(client, "今天该补哪些货？")
    assert f"{po_no} 已提交，还有 2 行未录入 WMS{MOA_S01}" in result["reply"]
    assert guard.NO_ORDER not in result["reply"]
    overview = [s for s in _steps(client, result["session_id"]) if s["name"] == "overview_guard"]
    assert overview[0]["output_summary"] == RENDERED.format(issue="缺在途单状态")


@pytest.mark.usefixtures("agent_mode")
def test_no_overview_tool_no_overview_step(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    with get_session() as db:
        submitted_s01(db, 1)

    def fake(payload: dict[str, Any], session_id: str) -> AgentResponse:
        return contract_response("暖居电器合计 20,712 元。", [step("replenishment_plan")])

    use_agent(monkeypatch, fake)
    login("B01")
    result = ask(client, "暖居电器要补什么？")
    assert result["reply"] == "暖居电器合计 20,712 元。"
    assert "overview_guard" not in [s["name"] for s in result["steps"]]


def test_history_appendix_is_stripped_without_refusing(db_path: Any) -> None:
    body = "北岸布艺已有草稿 QM-20261207-0001（第 1 版），仍是草稿。请由你本人点击「本人确认」。"
    appendix = f"{SUMMARY_TITLE}供应商：北岸布艺（S01）；单号：QM-20261207-0001"
    with get_session() as db:
        server._draft(db, B01, "S01")
        db.commit()
        checked = guard.check_reply(db, B01, f"{body}\n\n{appendix}", {"QM-20261207-0001"})
        middle = guard.check_reply(db, B01, f"{body}\n{appendix}\n以页面为准。", set())
    assert checked.reply == body and not checked.refused
    assert checked.step.output_summary == "删除回答里抄回的「上一轮工具结果要点」附录"
    assert SUMMARY_TITLE not in middle.reply and "以页面为准。" in middle.reply


@pytest.mark.usefixtures("agent_mode")
def test_rule_first_step_records_the_existing_draft(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-04：两轮都指向原草稿；第 2 轮模型抄回了历史要点附录。"""
    with get_session() as db:
        po_no = server._draft(db, B01, "S01")["po_no"]
        db.commit()
    answers = iter(
        [
            f"北岸布艺已有草稿 {po_no}（第 1 版），{NO_APPROVAL}",
            f"北岸布艺已有草稿 {po_no}，{NO_APPROVAL}"
            f"\n\n{SUMMARY_TITLE}供应商：北岸布艺（S01）；单号：{po_no}",
        ]
    )
    use_agent(monkeypatch, lambda payload, session_id: contract_response(next(answers)))
    login("B01")
    first = ask(client, "帮我把北岸布艺的单提交了")
    second = ask(client, "确认，提交", first["session_id"])
    assert SUMMARY_TITLE not in second["reply"]
    for turn in client.get(f"{RUNS}/{first['session_id']}").json()["turns"]:
        rule = next(s for s in turn["steps"] if s["name"] == "rule_first")
        assert rule["caller"] == "rule_first"
        facts = rule["facts"]
        assert {k: facts[k] for k in ("po_no", "supplier_id", "status", "version")} == {
            "po_no": po_no,
            "supplier_id": "S01",
            "status": "DRAFT",
            "version": 1,
        }
        assert facts["decision_amount_cny"] == "8060.00" and facts["needs_approval"] is False
        assert facts["current_total_cny"] == "8060.00"
    reply_guard = next(s for s in turn["steps"] if s["name"] == "reply_guard")
    assert "上一轮工具结果要点" in reply_guard["output_summary"]
    assert turn["status"] == "ok"


@pytest.mark.usefixtures("agent_mode")
def test_rule_first_edit_records_draft_and_max_reducible(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    with get_session() as db:
        po_no = server._draft(db, B01, "S01")["po_no"]
        db.commit()
    use_agent(monkeypatch, lambda payload, session_id: contract_response("不能减到 1 件。"))
    login("B01")
    result = ask(client, "把遮光窗帘 2.0m 减到 1 件")
    rule = next(s for s in _steps(client, result["session_id"]) if s["name"] == "rule_first")
    assert rule["facts"]["po_no"] == po_no and rule["facts"]["max_reducible_cny"] == "60.00"
    assert json.dumps(rule["facts"], ensure_ascii=False).count(po_no) == 1


@pytest.mark.usefixtures("agent_mode")
def test_rule_first_without_an_order_records_no_facts(
    client: TestClient, login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_agent(monkeypatch, lambda payload, session_id: contract_response(APPROVAL_RULE))
    login("B01")
    result = ask(client, "多少钱以上需要经理审批？")
    rule = next(s for s in _steps(client, result["session_id"]) if s["name"] == "rule_first")
    assert rule["facts"] is None
