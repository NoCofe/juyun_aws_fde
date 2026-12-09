"""每轮工具结果中的关键实体：供应商编号和名称、采购单号（Step 36、Step 37）。

只从本轮成功的工具调用和后端自己的数据里提取，不读模型的回答，所以模型编造的单号或
供应商不会进入实体。下一轮把实体作为该轮助手消息后附的「上一轮工具结果要点」传给 Agent；
回答核对用它判断单号是否真的出自工具结果。

Step 41：步骤摘要截断到 500 字，单号可能在截断处之后（例如 ``replenishment_overview`` 的
``not_replenished[].po_nos``）。所以单号不从摘要里取，而是按工具同样的可见范围在后端重新查询
完整结果后提取；只读工具才重查，``create_draft`` 的单号取本轮生成的草稿。
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.assistant.agent_client import AgentStepResult
from app.core.errors import AppError
from app.identity.service import AppUserView
from app.masterdata.models import Supplier
from app.mcp_gateway.overview import today_overview
from app.mcp_gateway.suppliers import resolve_supplier_id
from app.purchase import service as purchase
from app.purchase.models import PurchaseOrder

PO_NUMBER = re.compile(r"QM-\d{8}-\d{4}")
# 像单号的写法（含少一位、多一位、缺横线、小写）。不是标准写法、或不在工具结果里，都按编造处理。
PO_LIKE = re.compile(r"(?<![A-Za-z0-9])QM[-_ ]?\d{6,10}(?:[-_ ]?\d{1,6})?(?![0-9])", re.I)
MAX_SUPPLIERS = 10
MAX_ORDERS = 20
SUMMARY_TITLE = "【上一轮工具结果要点】"
# 这些工具的结果是本人可见的采购单列表；摘要被截断时由后端按同样的范围补全单号。
_ORDER_LIST_TOOLS = frozenset({"my_orders", "pending_approvals"})


@dataclass
class TurnEntities:
    suppliers: list[tuple[str, str]] = field(default_factory=list)  # (编号, 名称)
    po_nos: list[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not self.suppliers and not self.po_nos

    def to_json(self) -> str | None:
        if self.is_empty():
            return None
        return json.dumps(
            {"suppliers": [list(pair) for pair in self.suppliers], "po_nos": self.po_nos},
            ensure_ascii=False,
        )

    @classmethod
    def from_json(cls, raw: str | None) -> TurnEntities:
        if not raw:
            return cls()
        try:
            data = json.loads(raw)
            return cls(
                suppliers=[(str(sid), str(name)) for sid, name in data.get("suppliers", [])],
                po_nos=[str(po) for po in data.get("po_nos", [])],
            )
        except (ValueError, TypeError, AttributeError):
            return cls()


def summary_text(entities: TurnEntities) -> str:
    """附在助手消息后的要点；没有实体时返回空串。"""
    parts = []
    if entities.suppliers:
        parts.append("供应商：" + "、".join(f"{name}（{sid}）" for sid, name in entities.suppliers))
    if entities.po_nos:
        parts.append("单号：" + "、".join(entities.po_nos))
    return SUMMARY_TITLE + "；".join(parts) if parts else ""


def _unique(values: list[str], limit: int) -> list[str]:
    return list(dict.fromkeys(values))[:limit]


def _mentions(row: Supplier, text: str) -> bool:
    supplier_id = re.escape(row.supplier_id)
    return row.supplier_name in text or bool(
        re.search(rf"(?<![A-Z0-9]){supplier_id}(?![A-Z0-9])", text, re.I)
    )


def _facts_text(step: AgentStepResult) -> str:
    """成功的工具事实（``ok`` 为真）写成文本；没有事实或工具拒绝时为空串。"""
    if not step.facts or not step.facts.get("ok"):
        return ""
    return json.dumps(jsonable_encoder(step.facts), ensure_ascii=False)


def _visible_orders(db: Session, user: AppUserView) -> list[str]:
    """my_orders / pending_approvals 返回的范围：采购员本人的单；经理的待审批单。"""
    if user.role == "buyer":
        query = (
            select(PurchaseOrder.po_no)
            .join(Supplier, Supplier.supplier_id == PurchaseOrder.supplier_id)
            .where(PurchaseOrder.buyer_id == user.user_id, Supplier.buyer_id == user.user_id)
        )
    elif user.role == "manager":
        query = select(PurchaseOrder.po_no).where(PurchaseOrder.status == "PENDING_APPROVAL")
    else:
        return []
    return list(db.scalars(query.order_by(PurchaseOrder.po_no.desc()).limit(MAX_ORDERS)))


def _arguments(step: AgentStepResult) -> dict[str, Any]:
    try:
        value = json.loads(step.input_summary or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _plan(db: Session, user: AppUserView, step: AgentStepResult) -> dict[str, Any]:
    supplier = _arguments(step).get("supplier_id")
    if not isinstance(supplier, str) or not supplier.strip():
        return {}
    return purchase.get_plan(db, user, resolve_supplier_id(db, supplier))


# 只读工具的完整结果，按工具同样的可见范围（当前登录用户）在后端重新查询。总览按工具实际返回的
# 投影重查（含 ``supplier_status[].linked_orders`` 和 ``wms_reminders``）：一期总览不列已入 WMS
# 或次日同步后的关联订单，只按它重查会把回答里真实的旧单号当成编造（W8 Step 58，AC-18、AC-23）。
_REQUERY: dict[str, Callable[[Session, AppUserView, AgentStepResult], dict[str, Any]]] = {
    "replenishment_overview": lambda db, user, step: today_overview(db, user),
    "replenishment_plan": _plan,
}


def _full_result_orders(db: Session, user: AppUserView, step: AgentStepResult) -> list[str]:
    """重查这一步工具的完整结果，返回其中的单号；工具当时就会拒绝的（越权、不存在）返回空。"""
    reader = _REQUERY.get(step.name)
    if reader is None:
        return []
    try:
        data = reader(db, user, step)
    except AppError:
        return []
    return PO_NUMBER.findall(json.dumps(jsonable_encoder(data), ensure_ascii=False))


def extract(
    db: Session, user: AppUserView, steps: Sequence[AgentStepResult], po_no: str | None
) -> TurnEntities:
    """从本轮成功的工具步骤和本轮生成的草稿提取实体。采购员只保留本人负责的供应商。

    单号取自工具的完整结果（Step 41），不依赖截断到 500 字的摘要。
    """
    tools = [step for step in steps if step.type == "tool" and step.error is None]
    # 供应商也从后端重查的工具事实里取（W8 Step 58，MT-04）：摘要截断到 500 字，总览摘要里往往
    # 只剩第一家，只按摘要会把它当成上一轮唯一所指的供应商。
    text = "\n".join(
        f"{step.input_summary}\n{step.output_summary}\n{_facts_text(step)}" for step in tools
    )
    rows = db.scalars(
        select(Supplier)
        .options(load_only(Supplier.supplier_id, Supplier.supplier_name, Supplier.buyer_id))
        .order_by(Supplier.supplier_id)
    ).all()
    suppliers = [
        (row.supplier_id, row.supplier_name)
        for row in rows
        if _mentions(row, text) and (user.role != "buyer" or row.buyer_id == user.user_id)
    ][:MAX_SUPPLIERS]
    orders = [po_no] if po_no else []
    orders += PO_NUMBER.findall("\n".join(step.output_summary for step in tools))
    for step in tools:
        orders += _full_result_orders(db, user, step)
    if any(step.name in _ORDER_LIST_TOOLS for step in tools):
        orders += _visible_orders(db, user)
    return TurnEntities(suppliers=suppliers, po_nos=_unique(orders, MAX_ORDERS))
