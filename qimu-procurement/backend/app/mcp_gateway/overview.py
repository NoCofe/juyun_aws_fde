"""今日补货总览的业务投影（W8 Step 53）：今日建议、不补原因、关联订单状态和未录行数。

``replenishment_overview`` 工具、运行记录的工具事实和规则优先共用这一份投影，数据全部来自一期
采购服务（``purchase.get_overview``、``purchase.get_orders``），不由模型推算。关联订单只给单号、
状态和未录入 WMS 的行数，不给历史金额：历史金额只在用户问自己的采购单时由 ``my_orders`` 展开，
避免把本人旧单的金额当成今天的建议再说一遍（AC-18、AC-23）。
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.identity.service import AppUserView
from app.purchase import service as purchase

STATUS_TEXT = {
    "DRAFT": "草稿",
    "VOID": "已作废",
    "SUBMITTED": "已提交",
    "PENDING_APPROVAL": "待审批",
    "APPROVED": "已批准",
    "REJECTED": "已驳回",
    "IN_WMS": "已入 WMS",
}
# 会让今天不再重复建议的单：在途（R-14）和已入 WMS 的单（其数量已在 WMS 在途里）。
LINKED_STATUSES = (*purchase.IN_TRANSIT, "IN_WMS")
# 只看检查日当天和前一天的单（跨天不重复下单，AC-17、AC-18）。
LINKED_DAYS = 1


def _linked(item: dict[str, Any], check_date: date) -> bool:
    order_date = item["check_date"]
    return item["status"] in LINKED_STATUSES and order_date >= check_date - timedelta(
        days=LINKED_DAYS
    )


def linked_order_view(item: dict[str, Any]) -> dict[str, Any]:
    pending = int(item["lines_not_in_wms"]) if item["status"] != "IN_WMS" else 0
    return {
        "po_no": item["po_no"],
        "status": item["status"],
        "status_text": STATUS_TEXT[item["status"]],
        "wms_unentered_lines": pending,
    }


def _suggested_reason(row: dict[str, Any]) -> str:
    if row["meets_moa"]:
        base = "今日建议补货，已有草稿" if row["draft"] else "今日建议补货，达到起订额，可生成草稿"
        return base + ("；本人确认后需经理审批" if row["needs_approval"] else "")
    return "今日建议补货，但未达到起订额，不能生成草稿"


def _idle_reason(linked: list[dict[str, Any]]) -> str:
    if not linked:
        return "今天没有需要补货的商品"
    parts = []
    for order in linked:
        text = f"{order['po_no']} {order['status_text']}"
        if order["wms_unentered_lines"]:
            text += f"，还有 {order['wms_unentered_lines']} 行未录入 WMS"
        parts.append(text)
    if all(order["status"] == "IN_WMS" for order in linked):
        head = "原采购单已全部录入 WMS，在途已计入"
    else:
        head = "已有采购单在途"
    return f"{head}（{'；'.join(parts)}），今天不重复补货"


def today_overview(db: Session, user: AppUserView) -> dict[str, Any]:
    """一期总览加上每家供应商的今日结论和关联订单；只含当前采购员负责的供应商。"""
    data = purchase.get_overview(db, user)
    orders = purchase.get_orders(db, user, None)["items"]
    check_date: date = data["check_date"]
    linked: dict[str, list[dict[str, Any]]] = {}
    for item in orders:
        if _linked(item, check_date):
            linked.setdefault(item["supplier_id"], []).append(linked_order_view(item))
    suggested = {row["supplier_id"]: row for row in data["suppliers"]}
    status = []
    for info in data["moas_applied"]:
        supplier_id = info["supplier_id"]
        row = suggested.get(supplier_id)
        orders_for = linked.get(supplier_id, [])
        status.append(
            {
                "supplier_id": supplier_id,
                "supplier_name": info["supplier_name"],
                "suggested": row is not None,
                "reason": _suggested_reason(row) if row else _idle_reason(orders_for),
                "linked_orders": orders_for,
            }
        )
    reminders = [
        {
            "po_no": item["po_no"],
            "supplier_id": item["supplier_id"],
            "supplier_name": item["supplier_name"],
            "status": item["status"],
            "status_text": STATUS_TEXT[item["status"]],
            "wms_unentered_lines": item["lines_not_in_wms"],
        }
        for item in orders
        if item["status"] in purchase.WMS_REMINDERS and item["lines_not_in_wms"]
    ]
    return {**data, "supplier_status": status, "wms_reminders": reminders}


def overview_facts(data: dict[str, Any]) -> dict[str, Any]:
    """运行记录用的总览事实：每家是否今日建议、原因和关联订单（无历史金额）。"""
    suggested = {row["supplier_id"]: row for row in data["suppliers"]}
    # 今天适用的起订额（每家都有）：后端渲染总览时写给今天不补的供应商（W8 Step 58，AC-17）。
    applied = {
        info["supplier_id"]: str(info["moa"]["moa_cny"]) if info.get("moa") else None
        for info in data.get("moas_applied", [])
    }
    suppliers = []
    for row in data["supplier_status"]:
        item: dict[str, Any] = {
            "supplier_id": row["supplier_id"],
            "suggested": row["suggested"],
            "reason": row["reason"],
            "linked_orders": [
                {
                    "po_no": order["po_no"],
                    "status": order["status"],
                    "wms_unentered_lines": order["wms_unentered_lines"],
                }
                for order in row["linked_orders"]
            ],
            "moa_cny": applied.get(row["supplier_id"]),
        }
        if plan := suggested.get(row["supplier_id"]):
            item.update(
                total_cny=str(plan["total_cny"]),
                meets_moa=plan["meets_moa"],
                gap_cny=str(plan["gap_cny"]),
                needs_approval=plan["needs_approval"],
                # 今天适用的起订额，供总览补全写「未达到起订额 X 元」（W8 Step 58，AC-15）。
                moa_cny=str(plan["moa"]["moa_cny"]) if plan.get("moa") else None,
            )
        suppliers.append(item)
    return {
        "tool": "replenishment_overview",
        "ok": True,
        "check_date": str(data["check_date"]),
        "data_synced_at": data["data_synced_at"].isoformat(),
        "data_stale": data["data_stale"],
        "suppliers": suppliers,
        "wms_reminders": [
            {"po_no": item["po_no"], "wms_unentered_lines": item["wms_unentered_lines"]}
            for item in data["wms_reminders"]
        ],
    }
