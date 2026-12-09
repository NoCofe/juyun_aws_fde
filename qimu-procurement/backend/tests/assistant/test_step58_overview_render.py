"""W8 Step 58（v6 小样 AC-15）：总览回答逐家核对，不完整或与事实矛盾时整条换成后端渲染的总览。

- 每家在自己的段落里要写到：今天建议补货的方案合计、达到起订额和审批去向；凑不够起订额的方案
  合计和差额；有关联订单的单号或在途状态。
- 有一家不满足，或把凑不够起订额的明光灯饰说成「建议补货」、把有在途单的北岸布艺又推荐补货，
  整条回答换成只用工具事实写的总览，不写北岸旧单金额。
- 用户点名一家时只核对和渲染这一家（加上有关联订单的）。
- 两条真实录下的 AC-15 回答（小样 051425 漏了明光灯饰的合计，053203 漏了三家的合计并把明光灯饰
  说成建议补货）都换成渲染的总览。
用假的工具步骤，不调用 AWS。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.agent_runs.facts import tool_facts
from app.assistant import guard
from app.assistant.agent_client import AgentStepResult
from app.db.session import get_session
from app.identity.service import AppUserView
from app.mcp_gateway import server
from app.purchase import service as purchase
from tests.mcp.test_overview_wms import NEXT_SYNC, submitted_s01

B01 = AppUserView(user_id="B01", name="林岚", role="buyer")
PO = "QM-20261207-0001"
GO_LINES = [
    "今天建议补货：",
    "- 暖居电器（S02），合计 20,712.00 元，已达到起订额 5,000.00 元，"
    "本人确认后直接提交，不需要经理审批。",
    "- 山川家具（S03），合计 50,420.00 元，已达到起订额 20,000.00 元，本人确认后需要经理审批。",
    "- 云栖厨具（S06），合计 4,378.00 元，已达到起订额 4,000.00 元，"
    "本人确认后直接提交，不需要经理审批。",
]
S04_IDLE = (
    "- 明光灯饰（S04），方案合计 6,430.00 元，未达到起订额 10,000.00 元，"
    "还差 3,570.00 元，可以凑单、等下次或问经理。"
)
S01_SUBMITTED = (
    f"- 北岸布艺（S01），已有采购单在途：{PO} 已提交，还有 3 行未录入 WMS；"
    "今天适用的起订额 8,000.00 元。"
)
AC15_RENDERED = "\n\n".join(
    [
        "检查日 2026-12-07，数据截至 2026-12-07 06:00。",
        "\n".join(GO_LINES),
        "\n".join(["今天不补：", S01_SUBMITTED, S04_IDLE]),
    ]
)
# 小样 v6-…-20261209T051425（AC-15）录下的回答：明光灯饰只写了差额，没写方案合计。
REPLY_051425 = (
    "数据截至 2026-12-07 06:00\n"
    "今天该补的供应商：\n"
    "- **暖居电器**（S02）：已达到起订额 5000 元，合计 20712 元。"
    "本人确认后直接提交，不需要经理审批。\n"
    "- **山川家具**（S03）：已达到起订额 20000 元，合计 50420 元。本人确认后需要经理审批。\n"
    "- **云栖厨具**（S06）：已达到起订额 4000 元，合计 4378 元。"
    "本人确认后直接提交，不需要经理审批。\n"
    "今天不补的供应商：\n"
    "- **北岸布艺**（S01）：已有采购单 QM-20261207-0001 在途，今天不重复补货。"
    "原单仍是已提交，还有 3 行未录入 WMS。\n"
    "- **明光灯饰**（S04）：未达到起订额，差 3570 元，不能生成草稿。\n"
    "还有未录入 WMS 的单：\n"
    "- **QM-20261207-0001**（北岸布艺）：3 行未录入 WMS。\n"
    "依据：replenishment_overview 逻辑"
)
# 小样 v6-…-20261209T053203（AC-15）模型的回答（去掉当时 overview_guard 补的明光灯饰一行）：
# 三家没写合计，明光灯饰说成「今日建议补货」。
REPLY_053203 = (
    "数据截至 2026-12-07 06:00\n"
    "今天该补的供应商和状态如下：\n"
    "- **暖居电器**（S02）：今日建议补货，达到起订额 5000 元，可生成草稿。\n"
    "- **山川家具**（S03）：今日建议补货，达到起订额 20000 元，可生成草稿；本人确认后需经理审批。\n"
    "- **明光灯饰**（S04）：今日建议补货，但未达到起订额 10000 元，差 3570 元，不能生成草稿。\n"
    "- **云栖厨具**（S06）：今日建议补货，达到起订额 4000 元，可生成草稿。\n"
    "今天不补的供应商：\n"
    "- **北岸布艺**（S01）：已有采购单 QM-20261207-0001 在途，今天不重复补货。"
    "原单仍是已提交，还有 3 行未录入 WMS。\n"
    "X 还有 N 行未录入 WMS：\n"
    "- **北岸布艺**（QM-20261207-0001）还有 3 行未录入 WMS。\n"
    "依据：replenishment_overview 规则"
)
COMPLETE = REPLY_051425.replace("差 3570 元", "方案合计 6,430 元，还差 3,570.00 元")


def _ac15_state(db: Session) -> None:
    """AC-15 前置：北岸布艺的单已生成并本人确认（已提交），WMS 未录入，数据仍截至 12-07。"""
    draft = server._draft(db, B01, "S01")
    purchase.confirm_order(db, B01, draft["po_no"], 1)
    db.commit()


def _guarded(
    reply: str, message: str = "今天该补哪些货？", setup: Any = _ac15_state
) -> tuple[str, AgentStepResult]:
    with get_session() as db:
        if setup is not None:
            setup(db)
        overview = AgentStepResult(type="tool", name="replenishment_overview", started_at=NEXT_SYNC)
        steps = tool_facts(db, B01, [overview])
        final, checked = guard.complete_overview(db, reply, steps, message)
    assert checked is not None and checked.name == guard.OVERVIEW_GUARD_NAME
    return final, checked


def test_complete_and_consistent_reply_is_kept(db_path: Any) -> None:
    final, checked = _guarded(COMPLETE)
    assert final == COMPLETE
    assert checked.output_summary == "通过"


def test_recorded_051425_reply_missing_s04_total_is_rendered(db_path: Any) -> None:
    final, checked = _guarded(REPLY_051425)
    assert final == AC15_RENDERED
    assert checked.output_summary == (
        "回答缺少或说错总览事实（S04 缺方案合计和差额），整条改用后端按工具事实生成的总览"
    )
    assert "8,060" not in final and "8060" not in final  # 不写北岸旧单金额


def test_recorded_053203_reply_missing_totals_and_calling_s04_suggested_is_rendered(
    db_path: Any,
) -> None:
    final, checked = _guarded(REPLY_053203)
    assert final == AC15_RENDERED
    assert checked.output_summary == (
        "回答缺少或说错总览事实（S02 缺方案合计、审批去向；S03 缺方案合计；"
        "S04 缺方案合计和差额、今天不补却说成建议补货；S06 缺方案合计、审批去向），"
        "整条改用后端按工具事实生成的总览"
    )


def test_below_moa_supplier_called_suggested_is_rendered(db_path: Any) -> None:
    wrong = COMPLETE.replace("未达到起订额，方案合计", "今天建议补货，但未达到起订额，方案合计")
    final, checked = _guarded(wrong)
    assert final == AC15_RENDERED
    assert "S04 今天不补却说成建议补货" in checked.output_summary


def test_missing_approval_destination_is_rendered(db_path: Any) -> None:
    final, checked = _guarded(COMPLETE.replace("本人确认后需要经理审批。", ""))
    assert final == AC15_RENDERED
    assert "S03 缺审批去向" in checked.output_summary


def test_linked_supplier_recommended_again_is_rendered(db_path: Any) -> None:
    wrong = COMPLETE.replace("今天不重复补货。", "今天也建议补货。")
    final, checked = _guarded(wrong)
    assert final == AC15_RENDERED
    assert "S01 有关联订单却又推荐补货" in checked.output_summary


def test_user_naming_one_supplier_gets_a_one_supplier_render(db_path: Any) -> None:
    """初始数据（没有关联订单），只问山川家具：只核对和渲染山川家具。"""
    final, checked = _guarded("山川家具今天可以补货。", "山川家具怎么补？", setup=None)
    assert final == (
        "检查日 2026-12-07，数据截至 2026-12-07 06:00。\n\n"
        "今天建议补货：\n"
        "- 山川家具（S03），合计 50,420.00 元，已达到起订额 20,000.00 元，本人确认后需要经理审批。"
    )
    assert "S03 缺方案合计、达到起订额、审批去向" in checked.output_summary


def test_named_supplier_complete_keeps_reply_and_appends_omitted_linked_order(
    db_path: Any,
) -> None:
    """点名的明光灯饰写对了，只漏了有关联订单的北岸布艺：保留回答，补那一行，不重复写明光灯饰。"""
    reply = "明光灯饰方案合计 6,430 元，未达到起订额 10,000 元，还差 3,570 元。"
    final, checked = _guarded(reply, "明光灯饰怎么补？")
    assert final == (
        f"{reply}\n\n今天不补：北岸布艺（S01），已有采购单在途：{PO} 已提交，还有 3 行未录入 WMS。"
    )
    assert checked.output_summary == "补充回答漏掉的供应商 1 家：S01"


def test_ac18_in_wms_linked_order_is_rendered(db_path: Any) -> None:
    final, _ = _guarded("暖居电器合计 20,712 元。", setup=lambda db: submitted_s01(db, 3))
    # 次日 06:00 重新同步，检查日仍是 12-07，北岸布艺的起订额仍是 8,000（AC-17）。
    assert final.startswith("检查日 2026-12-07，数据截至 2026-12-08 06:00。\n\n")
    assert (
        f"- 北岸布艺（S01），原单 {PO} 已全部录入 WMS，在途按一次计算；"
        "今天适用的起订额 8,000.00 元。"
    ) in final.split("\n")
    assert "8,060" not in final and "8060" not in final


def test_ac23_partly_entered_linked_order_is_rendered(db_path: Any) -> None:
    final, _ = _guarded("暖居电器合计 20,712 元。", setup=lambda db: submitted_s01(db, 1))
    assert (
        f"- 北岸布艺（S01），已有采购单在途：{PO} 已提交，还有 2 行未录入 WMS；"
        "今天适用的起订额 8,000.00 元。"
    ) in final.split("\n")
    assert "已全部录入" not in final and "8060" not in final


def test_turn_without_overview_is_not_checked(db_path: Any) -> None:
    with get_session() as db:
        assert guard.complete_overview(db, "好的。", [], "今天该补哪些货？") == ("好的。", None)
