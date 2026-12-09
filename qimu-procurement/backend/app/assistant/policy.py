"""业务文档第 6 节收录的两份制度。未知问题不猜测或由模型补充。"""

from dataclasses import dataclass
from decimal import Decimal

from app.engine.types import APPROVAL_THRESHOLD_CNY

REPLENISHMENT_TITLE = "补货规则说明"
APPROVAL_TITLE = "采购审批权限表（2026 版）"
UNKNOWN_POLICY = "不知道，请问采购部经理。"


@dataclass(frozen=True)
class Policy:
    reply: str
    title: str
    reference: str


def money(amount: Decimal | str) -> str:
    return f"{Decimal(amount):,.2f}"


POLICIES = {
    "approval_threshold": Policy(
        f"判定金额超过 {APPROVAL_THRESHOLD_CNY:,.0f} 元，采购员本人确认后进入待审批；"
        f"不超过 {APPROVAL_THRESHOLD_CNY:,.0f} 元，本人确认后直接提交。"
        "判定金额取最初建议合计与当前合计中的较高值，减量不能绕过审批。",
        APPROVAL_TITLE,
        "业务需求 §6 · R-10",
    ),
    "below_moa": Policy(
        "候选加满仍不够起订额时，不生成草稿。可以：① 等下一个补货日重新计算；"
        "② 由采购员联系供应商协商免起订额；③ 告诉采购经理有缺货风险。"
        "内部审批不能豁免供应商起订额。",
        REPLENISHMENT_TITLE,
        "业务需求 §6 · R-08",
    ),
    "manual_confirmation": Policy(
        "必须由采购员登录后，在草稿页面核对并点击「本人确认提交」。"
        "在聊天里说「确认」不算，我不能代你确认、提交、审批或驳回。",
        APPROVAL_TITLE,
        "业务需求 §6 · R-10、R-13",
    ),
    "edit": Policy(
        "我不能在聊天里修改草稿。请到草稿页面操作：只能减少数量或删除凑单行，"
        "不能增加数量或超过最高库存，修改后仍须达到起订额。",
        REPLENISHMENT_TITLE,
        "业务需求 §6 · R-07、R-11",
    ),
    "top_up": Policy(
        "不能跨供应商凑单。凑单商品须在售、当天不需要补货、有补货空间且近 28 天有销量。"
        "按覆盖率从低到高选，达到起订额就停止，不能超过最高库存。",
        REPLENISHMENT_TITLE,
        "业务需求 §6 · R-03、R-05 至 R-07",
    ),
    "discontinued": Policy(
        "停产商品不能补货，也不能用来凑单。",
        REPLENISHMENT_TITLE,
        "业务需求 §6 · R-09",
    ),
    "stock": Policy(
        "在售商品的现有库存加在途数量不高于最低库存时，按补到最高库存计算数量。"
        "已经计入 WMS 的采购单行不再重复计算本系统在途。",
        REPLENISHMENT_TITLE,
        "业务需求 §6 · R-01、R-02、R-14",
    ),
    "moa_date": Policy(
        "只使用在检查日当天或之前已生效的最新一条起订额，不提前使用未来生效的金额。",
        REPLENISHMENT_TITLE,
        "业务需求 §6 · R-04",
    ),
}
