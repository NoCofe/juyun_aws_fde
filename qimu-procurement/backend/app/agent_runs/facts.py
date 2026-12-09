"""工具步骤的必要事实（W8 Step 51a，写入 ``agent_step.facts``）。

Agent 只传回截断到 500 字的摘要，评估和审阅需要完整、结构化的业务事实。事实由后端按当前
登录用户的可见范围重新调用同一批业务服务得到（与 Step 41 重查单号的做法一致），不读取 Agent
传回的内容；工具当时就会拒绝的调用（越权、不存在）记为 ``ok: false`` 和错误码，不含对方数据。
不含令牌，也不含其他采购员的数据。``create_draft`` 的事实是本轮真实生成的草稿回执。
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

from sqlalchemy.orm import Session

from app.agent_runs.entities import PO_NUMBER
from app.assistant.agent_client import AgentStepResult
from app.assistant.policy import POLICIES
from app.core.errors import AppError
from app.identity.service import AppUserView
from app.knowledge import answer_knowledge
from app.mcp_gateway.overview import overview_facts, today_overview
from app.mcp_gateway.receipts import draft_receipt, needs_approval
from app.mcp_gateway.suppliers import resolve_supplier_id
from app.purchase import service as purchase
from app.purchase.models import PurchaseOrder

_REFUSED = re.compile(r'"created"\s*:\s*false')
_CODE = re.compile(r'"code"\s*:\s*"([A-Z_]+)"')


def arguments(step: AgentStepResult) -> dict[str, Any]:
    try:
        value = json.loads(step.input_summary or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _plan(db: Session, user: AppUserView, args: dict[str, Any]) -> dict[str, Any]:
    supplier_id = resolve_supplier_id(db, str(args.get("supplier_id") or ""))
    plan = purchase.get_plan(db, user, supplier_id)
    return {
        "supplier_id": supplier_id,
        "total_cny": plan["total_cny"],
        "meets_moa": plan["meets_moa"],
        "gap_cny": plan["gap_cny"],
        "needs_approval": plan["needs_approval"],
        "moa_cny": plan["moa"]["moa_cny"] if plan["moa"] else None,
        "lines": [
            {"sku": line["sku"], "qty": line["qty"], "line_type": line["line_type"]}
            for line in plan["lines"]
        ],
        "excluded": [item["sku"] for item in plan["excluded"]],
        "not_replenished": [
            {"sku": item["sku"], "reason_code": item["reason_code"]}
            for item in plan["not_replenished"]
            if item["supplier_id"] == supplier_id
        ],
        "options": plan["options"],
    }


def _orders(db: Session, user: AppUserView, _: dict[str, Any]) -> dict[str, Any]:
    items = purchase.get_orders(db, user, None)["items"]
    return {
        "orders": [
            {
                "po_no": item["po_no"],
                "supplier_id": item["supplier_id"],
                "status": item["status"],
                "decision_amount_cny": item["decision_amount_cny"],
                "needs_approval": needs_approval(item["decision_amount_cny"]),
                "wms_unentered_lines": item["lines_not_in_wms"],
                "rejection_reason": item["rejection_reason"],
            }
            for item in items
        ]
    }


def _pending(db: Session, user: AppUserView, _: dict[str, Any]) -> dict[str, Any]:
    items = purchase.get_pending(db, user)["items"]
    return {
        "orders": [
            {
                "po_no": item["po_no"],
                "supplier_id": item["supplier_id"],
                "decision_amount_cny": item["decision_amount_cny"],
            }
            for item in items
        ]
    }


def _top_up(db: Session, user: AppUserView, args: dict[str, Any]) -> dict[str, Any]:
    supplier_id = resolve_supplier_id(db, str(args.get("supplier_id") or ""))
    sku = str(args.get("sku") or "")
    try:
        purchase.check_top_up(db, user, supplier_id, sku)
    except AppError as err:
        if err.code == "DISCONTINUED_PRODUCT":
            return {"supplier_id": supplier_id, "sku": sku, "eligible": False, "reason": err.code}
        if err.code == "NOT_TOP_UP_CANDIDATE":
            reason = str(err.details.get("reason", ""))
            return {"supplier_id": supplier_id, "sku": sku, "eligible": False, "reason": reason}
        raise
    return {"supplier_id": supplier_id, "sku": sku, "eligible": True, "reason": None}


def _policy(_: Session, __: AppUserView, args: dict[str, Any]) -> dict[str, Any]:
    topic = str(args.get("topic") or "")
    policy = POLICIES.get(topic)
    if policy is None:
        raise AppError(400, "BAD_REQUEST", "未知制度题目")
    return {"topic": topic, "source": policy.title, "section": policy.reference}


def knowledge_sources(query: str) -> list[dict[str, Any]]:
    result = answer_knowledge(query, allow_scenarios=True) if query else None
    return [source.model_dump() for source in result.sources] if result else []


def _knowledge(_: Session, __: AppUserView, args: dict[str, Any]) -> dict[str, Any]:
    return {"sources": knowledge_sources(str(args.get("query") or ""))}


_READERS = {
    "replenishment_plan": _plan,
    "my_orders": _orders,
    "pending_approvals": _pending,
    "top_up_check": _top_up,
    "procurement_policy": _policy,
    "procurement_knowledge": _knowledge,
}


def _draft_facts(
    db: Session, step: AgentStepResult, drafts: Sequence[PurchaseOrder], used: set[str]
) -> dict[str, Any]:
    if _REFUSED.search(step.output_summary or ""):
        code = _CODE.search(step.output_summary or "")
        return {"tool": "create_draft", "ok": False, "code": code.group(1) if code else "REFUSED"}
    named = set(PO_NUMBER.findall(step.output_summary or ""))
    order = next((o for o in drafts if o.po_no in named and o.po_no not in used), None)
    if order is None:
        # 摘要里没有单号时，按生成顺序取本轮下一张还没对应上的草稿。
        order = next((o for o in drafts if o.po_no not in used), None)
    if order is None:
        return {"tool": "create_draft", "ok": False, "code": "NO_RECEIPT"}
    used.add(order.po_no)
    return draft_receipt(db, order)


def tool_facts(
    db: Session,
    user: AppUserView,
    steps: Sequence[AgentStepResult],
    drafts: Sequence[PurchaseOrder] = (),
) -> list[AgentStepResult]:
    """给每个工具步骤补上必要事实；已有事实的步骤（后端代执行）保持不变。"""
    used: set[str] = set()
    result = []
    for step in steps:
        if step.type != "tool" or step.facts is not None:
            if step.facts and step.facts.get("po_no"):
                used.add(str(step.facts["po_no"]))
            result.append(step)
            continue
        result.append(step.model_copy(update={"facts": _one(db, user, step, drafts, used)}))
    return result


def _one(
    db: Session,
    user: AppUserView,
    step: AgentStepResult,
    drafts: Sequence[PurchaseOrder],
    used: set[str],
) -> dict[str, Any]:
    if step.error is not None:
        return {"tool": step.name, "ok": False, "code": "TOOL_ERROR"}
    if step.name == "create_draft":
        return _draft_facts(db, step, drafts, used)
    try:
        if step.name == "replenishment_overview":
            return overview_facts(today_overview(db, user))
        reader = _READERS.get(step.name)
        if reader is None:
            return {"tool": step.name, "ok": False, "code": "UNKNOWN_TOOL"}
        return {"tool": step.name, "ok": True, **reader(db, user, arguments(step))}
    except AppError as err:
        return {"tool": step.name, "ok": False, "code": err.code}
