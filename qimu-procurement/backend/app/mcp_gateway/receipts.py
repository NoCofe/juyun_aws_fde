"""业务判定和动作回执（W8 Step 51、52）：审批去向、生成草稿的回执、被替换的旧草稿。

全部取自一期采购单数据和审批线常量，不由模型推算。回执只含本人可见的必要事实，
用于回答、运行记录的工具事实（``agent_step.facts``）和守卫核对。
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.types import APPROVAL_THRESHOLD_CNY
from app.purchase.models import AuditEvent, PurchaseOrder

# 同一次生成里「作废旧草稿」和「建新草稿」在同一事务内先后发生，间隔远小于这个窗口。
_SAME_GENERATION = timedelta(seconds=5)


def needs_approval(decision_amount: Decimal | str) -> bool:
    """判定金额超过 50,000 元才需要经理审批；恰好等于时不需要（R-10）。"""
    return Decimal(decision_amount) > APPROVAL_THRESHOLD_CNY


def approval_route(decision_amount: Decimal | str) -> str:
    """本人确认后的去向，说给用户的固定说法。"""
    if needs_approval(decision_amount):
        return "超过 50,000 元，本人确认后进入待审批，需要经理审批"
    return "不超过 50,000 元，本人确认后直接提交，不需要经理审批"


def replaced_draft(db: Session, order: PurchaseOrder) -> str | None:
    """生成这张草稿时被替换作废的同一供应商旧草稿单号（R-16），没有时为 None。"""
    rows = db.execute(
        select(PurchaseOrder.po_no, AuditEvent.occurred_at)
        .join(AuditEvent, AuditEvent.po_no == PurchaseOrder.po_no)
        .where(
            PurchaseOrder.supplier_id == order.supplier_id,
            PurchaseOrder.buyer_id == order.buyer_id,
            PurchaseOrder.check_date == order.check_date,
            PurchaseOrder.status == "VOID",
            PurchaseOrder.void_reason == "REPLACED",
            PurchaseOrder.po_no < order.po_no,
            AuditEvent.action == "VOIDED",
        )
        .order_by(PurchaseOrder.po_no.desc())
    ).all()
    # 时间在 Python 里比较（库里是 ISO 文本，按文本比较不可靠）。
    for po_no, voided_at in rows:
        if order.created_at - _SAME_GENERATION <= voided_at <= order.created_at:
            return str(po_no)
    return None


def draft_receipt(db: Session, order: PurchaseOrder) -> dict[str, Any]:
    """一次成功生成草稿的回执（工具事实）。状态取当前数据库里的值。"""
    return {
        "tool": "create_draft",
        "ok": True,
        "po_no": order.po_no,
        "supplier_id": order.supplier_id,
        "status": order.status,
        "total_cny": f"{order.current_total_cny:.2f}",
        "decision_amount_cny": f"{order.decision_amount_cny:.2f}",
        "needs_approval": needs_approval(order.decision_amount_cny),
        "lines": [{"sku": line.sku, "qty": line.qty} for line in order.lines],
        "voided_po_no": replaced_draft(db, order),
        "confirm_url": f"/orders/{order.po_no}",
    }
