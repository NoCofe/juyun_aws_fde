"""一期补货入口、采购单状态机、审计和模拟联动。"""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.engine import (
    EngineInput,
    EngineOutput,
    MoaInput,
    ProductInput,
    SupplierInput,
    SupplierPlan,
    SystemOnOrder,
    compute,
    rules,
)
from app.engine.types import APPROVAL_THRESHOLD_CNY, LINE_TOP_UP, STATUS_DISCONTINUED
from app.identity.models import AppUser
from app.identity.service import AppUserView, require_role
from app.masterdata import service as master
from app.masterdata.models import CheckDate, InventorySnapshot, Supplier, WmsPoLine
from app.purchase.models import AuditEvent, PoNumberSequence, PurchaseOrder, PurchaseOrderLine

ZERO = Decimal("0.00")
IN_TRANSIT = ("SUBMITTED", "PENDING_APPROVAL", "APPROVED")
WMS_REMINDERS = ("SUBMITTED", "APPROVED")
ORDER_STATUSES = ("DRAFT", "VOID", *IN_TRANSIT, "REJECTED", "IN_WMS")


def _now() -> datetime:
    return datetime.now(rules.BUSINESS_TZ)


def lock_mutations(db: Session) -> None:
    """序列、状态核对和主数据模拟操作共用检查日锁；在读取业务数据前获取。"""
    db.execute(
        update(CheckDate)
        .where(CheckDate.id == master.CHECK_DATE_ID)
        .values(check_date=CheckDate.check_date)
    )


def _owned_supplier(db: Session, user: AppUserView, supplier_id: str) -> Supplier:
    require_role(user, "buyer")
    supplier = master.get_supplier(db, supplier_id)
    if supplier is None or supplier.buyer_id != user.user_id:
        raise AppError(403, "FORBIDDEN", "没有权限")
    return supplier


def _money(amount: Decimal) -> str:
    return f"{amount:.2f}"


def _moa_view(moa: Any) -> dict[str, Any] | None:
    if moa is None:
        return None
    return {"moa_cny": _money(moa.moa_cny), "effective_from": moa.effective_from}


def _stored_moa(amount: Decimal, effective_from: date) -> dict[str, Any]:
    return {"moa_cny": _money(amount), "effective_from": effective_from}


def _system_in_transit(db: Session, skus: list[str]) -> dict[str, list[SystemOnOrder]]:
    # 用 WMS 行的外部单号 + SKU 实时核对；不使用缓存标记来计算在途。
    in_wms = (
        select(WmsPoLine.sku)
        .where(
            WmsPoLine.source_ref == PurchaseOrderLine.po_no, WmsPoLine.sku == PurchaseOrderLine.sku
        )
        .exists()
    )
    rows = db.execute(
        select(PurchaseOrderLine.sku, PurchaseOrderLine.po_no, PurchaseOrderLine.qty)
        .join(PurchaseOrder, PurchaseOrderLine.po_no == PurchaseOrder.po_no)
        .where(PurchaseOrder.status.in_(IN_TRANSIT), PurchaseOrderLine.sku.in_(skus), ~in_wms)
        .order_by(PurchaseOrderLine.po_no, PurchaseOrderLine.sku)
    )
    result: dict[str, list[SystemOnOrder]] = {}
    for sku, po_no, qty in rows:
        result.setdefault(sku, []).append(SystemOnOrder(po_no, qty))
    return result


def _snapshots(db: Session, skus: list[str], check_date: date) -> dict[str, InventorySnapshot]:
    # 模拟检查日向前移动时使用截至当天的最近快照；从不读取未来数据。
    latest = (
        select(InventorySnapshot.sku, func.max(InventorySnapshot.snapshot_date).label("date"))
        .where(InventorySnapshot.sku.in_(skus), InventorySnapshot.snapshot_date <= check_date)
        .group_by(InventorySnapshot.sku)
        .subquery()
    )
    rows = db.scalars(
        select(InventorySnapshot).join(
            latest,
            (InventorySnapshot.sku == latest.c.sku)
            & (InventorySnapshot.snapshot_date == latest.c.date),
        )
    )
    return {row.sku: row for row in rows}


def _engine_supplier(db: Session, supplier: Supplier, check_date: date) -> SupplierInput:
    products = master.list_products(db, supplier.supplier_id)
    skus = [p.sku for p in products]
    stock = _snapshots(db, skus, check_date)
    wms = master.wms_open_on_order(db, skus)
    system = _system_in_transit(db, skus)
    sales = master.get_sales_28d(db, skus)
    return SupplierInput(
        supplier.supplier_id,
        supplier.supplier_name,
        [
            MoaInput(row.moa_cny, row.effective_from)
            for row in master.list_moas(db, supplier.supplier_id)
        ],
        [
            ProductInput(
                product.sku,
                product.product_name,
                product.status,
                product.unit_cost_cny,
                stock[product.sku].min_qty,
                stock[product.sku].max_qty,
                stock[product.sku].on_hand_qty,
                wms[product.sku],
                system.get(product.sku, []),
                sales.get(product.sku, 0),
            )
            for product in products
            if product.sku in stock
        ],
    )


def _engine(db: Session, suppliers: list[Supplier]) -> tuple[EngineOutput, list[SupplierInput]]:
    check_date = master.get_check_date(db)
    inputs = [_engine_supplier(db, supplier, check_date) for supplier in suppliers]
    return compute(EngineInput(check_date, master.get_data_synced_at(db), inputs)), inputs


def _latest_order(
    db: Session, supplier_id: str, buyer_id: str, check_date: date | None, status: str | None = None
) -> PurchaseOrder | None:
    query = select(PurchaseOrder).where(
        PurchaseOrder.supplier_id == supplier_id, PurchaseOrder.buyer_id == buyer_id
    )
    if check_date is not None:
        query = query.where(PurchaseOrder.check_date == check_date)
    if status is not None:
        query = query.where(PurchaseOrder.status == status)
    return db.scalars(
        query.order_by(PurchaseOrder.check_date.desc(), PurchaseOrder.po_no.desc()).limit(1)
    ).first()


def _plan_totals(plan: SupplierPlan | None) -> dict[str, Any]:
    return {
        "total_cny": _money(plan.total_cny if plan else ZERO),
        "meets_moa": bool(plan and plan.meets_moa),
        "gap_cny": _money(plan.gap_cny if plan else ZERO),
        "needs_approval": bool(plan and plan.needs_approval),
    }


def get_overview(db: Session, user: AppUserView) -> dict[str, Any]:
    require_role(user, "buyer")
    output, _ = _engine(db, master.list_suppliers_for_buyer(db, user.user_id))
    suppliers = []
    for plan in output.suppliers:
        draft = _latest_order(db, plan.supplier_id, user.user_id, output.check_date, "DRAFT")
        current_draft = draft if draft and draft.data_synced_at == output.data_synced_at else None
        suppliers.append(
            {
                "supplier_id": plan.supplier_id,
                "supplier_name": plan.supplier_name,
                "moa": _moa_view(plan.moa),
                "next_moa": _moa_view(plan.next_moa),
                **_plan_totals(plan),
                "next_action": (
                    "VIEW_DRAFT"
                    if current_draft
                    else "VIEW_PLAN"
                    if plan.meets_moa
                    else "VIEW_OPTIONS"
                ),
                "draft": (
                    {"po_no": current_draft.po_no, "version": current_draft.version}
                    if current_draft
                    else None
                ),
            }
        )
    return {
        "check_date": output.check_date,
        "data_synced_at": output.data_synced_at,
        "data_stale": output.data_stale,
        "suppliers": suppliers,
        "not_replenished": [asdict(item) for item in output.not_replenished],
        "moas_applied": [
            {
                "supplier_id": item.supplier_id,
                "supplier_name": item.supplier_name,
                "moa": _moa_view(item.moa),
                "next_moa": _moa_view(item.next_moa),
            }
            for item in output.moas_applied
        ],
    }


def get_plan(db: Session, user: AppUserView, supplier_id: str) -> dict[str, Any]:
    supplier = _owned_supplier(db, user, supplier_id)
    output, inputs = _engine(db, [supplier])
    plan = next(iter(output.suppliers), None)
    info = output.moas_applied[0]
    rejection = _latest_order(db, supplier_id, user.user_id, None, "REJECTED")
    return {
        "supplier_id": supplier_id,
        "supplier_name": supplier.supplier_name,
        "check_date": output.check_date,
        "data_synced_at": output.data_synced_at,
        "data_stale": output.data_stale,
        "moa": _moa_view(info.moa),
        "next_moa": _moa_view(info.next_moa),
        "lines": [
            {
                **asdict(line),
                "unit_cost_cny": _money(line.unit_cost_cny),
                "amount_cny": _money(line.amount_cny),
                "cover_ratio": f"{line.cover_ratio:.4f}",
            }
            for line in (plan.lines if plan else [])
        ],
        **_plan_totals(plan),
        "options": plan.options if plan else [],
        "excluded": (
            [asdict(item) for item in plan.excluded]
            if plan
            else [
                {"sku": p.sku, "product_name": p.product_name, "reason_code": "DISCONTINUED"}
                for p in inputs[0].products
                if p.status == STATUS_DISCONTINUED
            ]
        ),
        "last_rejection": (
            {"po_no": rejection.po_no, "reason": rejection.rejection_reason} if rejection else None
        ),
        "not_replenished": [asdict(item) for item in output.not_replenished],
    }


def check_top_up(db: Session, user: AppUserView, supplier_id: str, sku: str) -> dict[str, bool]:
    supplier = _owned_supplier(db, user, supplier_id)
    master_product = next((p for p in master.list_products(db, supplier_id) if p.sku == sku), None)
    if master_product is None:
        raise AppError(404, "NOT_FOUND", "商品不存在")
    if master_product.status == STATUS_DISCONTINUED:
        raise AppError(422, "DISCONTINUED_PRODUCT", "商品已停产，不能用来凑单")
    supplier_input = _engine_supplier(db, supplier, master.get_check_date(db))
    product = next((p for p in supplier_input.products if p.sku == sku), None)
    reason = None
    if product is not None and rules.needs_replenishment(product):
        reason = "NEEDS_REPLENISHMENT"
    elif product is None or rules.room_qty(product) <= 0:
        reason = "NO_ROOM"
    elif product.qty_sold_28d <= 0:
        reason = "NO_SALES"
    if reason:
        raise AppError(422, "NOT_TOP_UP_CANDIDATE", "该商品不符合凑单条件", {"reason": reason})
    return {"eligible": True}


def _event(
    db: Session, order: PurchaseOrder, action: str, actor_id: str, reason: str | None = None
) -> None:
    db.add(
        AuditEvent(
            event_id=uuid.uuid4().hex,
            po_no=order.po_no,
            action=action,
            actor_id=actor_id,
            occurred_at=_now(),
            suggested_total_cny=order.suggested_total_cny,
            current_total_cny=order.current_total_cny,
            decision_amount_cny=order.decision_amount_cny,
            data_synced_at=order.data_synced_at,
            moa_cny=order.moa_cny,
            moa_effective_from=order.moa_effective_from,
            reason=reason,
        )
    )


def _void(db: Session, order: PurchaseOrder, actor_id: str, reason: str) -> None:
    order.status = "VOID"
    order.void_reason = reason
    _event(db, order, "VOIDED", actor_id, reason)


def _next_number(db: Session, check_date: date) -> str:
    seq = db.get(PoNumberSequence, check_date)
    if seq is None:
        seq = PoNumberSequence(check_date=check_date, last_seq=0)
        db.add(seq)
    if seq.last_seq >= 9999:
        raise AppError(409, "INVALID_STATE", "当日采购单编号已用完")
    seq.last_seq += 1
    return f"QM-{check_date:%Y%m%d}-{seq.last_seq:04d}"


def create_draft(db: Session, user: AppUserView, supplier_id: str) -> PurchaseOrder:
    require_role(user, "buyer")
    lock_mutations(db)
    supplier = _owned_supplier(db, user, supplier_id)
    output, _ = _engine(db, [supplier])
    plan = next(iter(output.suppliers), None)
    if plan is None or not plan.lines or not plan.meets_moa:
        details = {"gap_cny": _money(plan.gap_cny if plan else ZERO)}
        if output.moas_applied[0].moa is None:
            details["reason"] = "MOA_NOT_CONFIGURED"
            raise AppError(422, "MOA_NOT_REACHABLE", "没有生效的起订额，无法生成草稿", details)
        raise AppError(422, "MOA_NOT_REACHABLE", "没有可生成草稿的达标方案", details)

    old = _latest_order(db, supplier_id, user.user_id, output.check_date, "DRAFT")
    if old is not None:
        _void(db, old, user.user_id, "REPLACED")
    number = _next_number(db, output.check_date)
    order = PurchaseOrder(
        po_no=number,
        supplier_id=supplier_id,
        buyer_id=user.user_id,
        check_date=output.check_date,
        status="DRAFT",
        version=1,
        suggested_total_cny=plan.total_cny,
        current_total_cny=plan.total_cny,
        decision_amount_cny=plan.total_cny,
        moa_cny=plan.moa.moa_cny,
        moa_effective_from=plan.moa.effective_from,
        data_synced_at=output.data_synced_at,
        created_at=_now(),
        lines=[
            PurchaseOrderLine(
                sku=line.sku,
                product_name=line.product_name,
                position=position,
                line_type=line.line_type,
                suggested_qty=line.qty,
                room_qty=line.room_qty,
                qty=line.qty,
                unit_cost_cny=line.unit_cost_cny,
                amount_cny=line.amount_cny,
                cover_ratio=f"{line.cover_ratio:.4f}",
                reason=line.reason,
                in_wms=False,
            )
            for position, line in enumerate(plan.lines)
        ],
    )
    db.add(order)
    db.flush()
    _event(db, order, "GENERATED", user.user_id)
    return order


def _load_order(db: Session, po_no: str) -> PurchaseOrder:
    order = db.get(PurchaseOrder, po_no)
    if order is None:
        raise AppError(404, "NOT_FOUND", "采购单不存在")
    return order


def _owned_order(db: Session, user: AppUserView, po_no: str) -> PurchaseOrder:
    require_role(user, "buyer")
    order = _load_order(db, po_no)
    if order.buyer_id != user.user_id or order.supplier.buyer_id != user.user_id:
        raise AppError(403, "FORBIDDEN", "没有权限")
    return order


def get_order(db: Session, user: AppUserView, po_no: str) -> PurchaseOrder:
    if user.role == "buyer":
        return _owned_order(db, user, po_no)
    require_role(user, "manager")
    order = _load_order(db, po_no)
    if order.status != "PENDING_APPROVAL" and order.approver_id != user.user_id:
        raise AppError(403, "FORBIDDEN", "没有权限")
    return order


def _draft_invalid(reason: str) -> AppError:
    return AppError(409, "DRAFT_INVALID", "草稿已失效，请重新生成", {"reason": reason})


def _check_draft(db: Session, order: PurchaseOrder, version: int) -> None:
    if order.status == "VOID":
        raise _draft_invalid("VOID")
    if order.status != "DRAFT":
        raise AppError(409, "INVALID_STATE", "只有草稿可以操作")
    latest = _latest_order(db, order.supplier_id, order.buyer_id, order.check_date)
    if latest is None or latest.po_no != order.po_no:
        raise _draft_invalid("NOT_LATEST")
    if version != order.version:
        raise _draft_invalid("STALE_VERSION")
    if order.data_synced_at != master.get_data_synced_at(db):
        raise _draft_invalid("DATA_RESYNCED")


def _rooms(db: Session, order: PurchaseOrder) -> dict[str, int]:
    current = _engine_supplier(db, order.supplier, order.check_date)
    return {p.sku: rules.room_qty(p) if rules.is_active(p) else 0 for p in current.products}


def update_lines(
    db: Session,
    user: AppUserView,
    po_no: str,
    version: int,
    quantities: list[tuple[str, int]],
    remove: list[str],
) -> PurchaseOrder:
    require_role(user, "buyer")
    lock_mutations(db)
    order = _owned_order(db, user, po_no)
    _check_draft(db, order, version)
    lines = {line.sku: line for line in order.lines}
    changes = dict(quantities)
    removals = set(remove)
    if (
        len(changes) != len(quantities)
        or len(removals) != len(remove)
        or changes.keys() & removals
        or not (changes.keys() | removals) <= lines.keys()
    ):
        raise AppError(400, "BAD_REQUEST", "修改中存在不存在、重复或冲突的商品")
    for sku in remove:
        if lines[sku].line_type != LINE_TOP_UP:
            raise AppError(422, "LINE_NOT_REMOVABLE", "只能删除凑单行")
    rooms = _rooms(db, order)
    for sku, qty in quantities:
        room = rooms.get(sku, 0)
        if qty > lines[sku].qty:
            violations: list[dict[str, str | int]] = [{"code": "QTY_INCREASE_NOT_ALLOWED"}]
            if qty > room:
                violations.append({"code": "EXCEEDS_MAX_STOCK", "room_qty": room})
            raise AppError(
                422, "QTY_INCREASE_NOT_ALLOWED", "只能减少，不能增加", {"violations": violations}
            )
        if qty > room:
            raise AppError(422, "EXCEEDS_MAX_STOCK", "超过最高库存", {"room_qty": room})

    remaining = [line for line in order.lines if line.sku not in removals]
    total = sum((changes.get(line.sku, line.qty) * line.unit_cost_cny for line in remaining), ZERO)
    if total < order.moa_cny:
        raise AppError(
            422,
            "BELOW_MOA",
            "修改后低于起订额",
            {"max_reducible_cny": _money(max(ZERO, order.current_total_cny - order.moa_cny))},
        )

    for line in remaining:
        if line.sku in changes:
            line.qty = changes[line.sku]
            line.amount_cny = line.qty * line.unit_cost_cny
    order.lines = remaining
    order.current_total_cny = total
    order.decision_amount_cny = max(order.suggested_total_cny, total)
    order.version += 1
    _event(db, order, "MODIFIED", user.user_id)
    return order


def confirm_order(db: Session, user: AppUserView, po_no: str, version: int) -> PurchaseOrder:
    require_role(user, "buyer")
    lock_mutations(db)
    order = _owned_order(db, user, po_no)
    if order.status in (*IN_TRANSIT, "IN_WMS"):
        if version != order.version:
            raise _draft_invalid("STALE_VERSION")
        return order
    _check_draft(db, order, version)

    rooms = _rooms(db, order)
    if any(line.qty > rooms.get(line.sku, 0) for line in order.lines):
        raise _draft_invalid("EXCEEDS_MAX")
    moas = [
        MoaInput(row.moa_cny, row.effective_from) for row in master.list_moas(db, order.supplier_id)
    ]
    current_moa = rules.select_moa(moas, order.check_date)
    if (
        current_moa is None
        or not order.lines
        or order.current_total_cny < max(order.moa_cny, current_moa.moa_cny)
    ):
        raise _draft_invalid("BELOW_MOA")

    needs_approval = order.decision_amount_cny > APPROVAL_THRESHOLD_CNY
    order.status = "PENDING_APPROVAL" if needs_approval else "SUBMITTED"
    order.confirmed_at = _now()
    action = "CONFIRMED_PENDING" if needs_approval else "CONFIRMED_SUBMITTED"
    _event(db, order, action, user.user_id)
    return order


def decide_order(
    db: Session, user: AppUserView, po_no: str, approved: bool, reason: str | None = None
) -> PurchaseOrder:
    require_role(user, "manager")
    lock_mutations(db)
    order = _load_order(db, po_no)
    if order.status != "PENDING_APPROVAL":
        raise AppError(409, "INVALID_STATE", "采购单不处于待审批状态")
    reason = reason.strip() if reason else None
    if not approved and not reason:
        raise AppError(422, "REASON_REQUIRED", "请填写驳回原因")
    order.status = "APPROVED" if approved else "REJECTED"
    order.approver_id = user.user_id
    order.approver = db.get(AppUser, user.user_id)
    order.decided_at = _now()
    order.rejection_reason = reason if not approved else None
    _event(db, order, order.status, user.user_id, order.rejection_reason)
    if approved and order.wms_matched_by is not None and not _lines_not_in_wms(order):
        _move_to_in_wms(db, order, order.wms_matched_by)
    return order


def _lines_not_in_wms(order: PurchaseOrder) -> int:
    return sum(not line.in_wms for line in order.lines)


def order_view(order: PurchaseOrder) -> dict[str, Any]:
    return {
        "po_no": order.po_no,
        "supplier_id": order.supplier_id,
        "supplier_name": order.supplier.supplier_name,
        "buyer_id": order.buyer_id,
        "buyer_name": order.buyer.name,
        "approver_name": order.approver.name if order.approver is not None else None,
        "check_date": order.check_date,
        "status": order.status,
        "version": order.version,
        "suggested_total_cny": _money(order.suggested_total_cny),
        "current_total_cny": _money(order.current_total_cny),
        "decision_amount_cny": _money(order.decision_amount_cny),
        "moa": _stored_moa(order.moa_cny, order.moa_effective_from),
        "max_reducible_cny": (
            _money(max(ZERO, order.current_total_cny - order.moa_cny))
            if order.status == "DRAFT"
            else None
        ),
        "data_synced_at": order.data_synced_at,
        "lines": [
            {
                "sku": line.sku,
                "product_name": line.product_name,
                "line_type": line.line_type,
                "qty": line.qty,
                "unit_cost_cny": _money(line.unit_cost_cny),
                "amount_cny": _money(line.amount_cny),
                "cover_ratio": line.cover_ratio,
                "reason": line.reason,
                "suggested_qty": line.suggested_qty,
                "room_qty": line.room_qty,
                "in_wms": line.in_wms,
                "removable": line.line_type == LINE_TOP_UP,
            }
            for line in order.lines
        ],
        "lines_not_in_wms": _lines_not_in_wms(order),
        "void_reason": order.void_reason,
        "rejection_reason": order.rejection_reason,
        "created_at": order.created_at,
        "confirmed_at": order.confirmed_at,
        "decided_at": order.decided_at,
    }


def get_orders(db: Session, user: AppUserView, status: str | None) -> dict[str, Any]:
    require_role(user, "buyer")
    if status is not None and status not in ORDER_STATUSES:
        raise AppError(400, "BAD_REQUEST", "采购单状态不合法")
    orders = db.scalars(
        select(PurchaseOrder)
        .join(Supplier, Supplier.supplier_id == PurchaseOrder.supplier_id)
        .where(PurchaseOrder.buyer_id == user.user_id, Supplier.buyer_id == user.user_id)
        .order_by(PurchaseOrder.created_at.desc(), PurchaseOrder.po_no.desc())
    ).all()
    return {
        "items": [order_view(order) for order in orders if status in (None, order.status)],
        "reminders": [
            {"po_no": order.po_no, "lines_not_in_wms": _lines_not_in_wms(order)}
            for order in orders
            if order.status in WMS_REMINDERS and _lines_not_in_wms(order)
        ],
    }


def get_pending(db: Session, user: AppUserView) -> dict[str, Any]:
    require_role(user, "manager")
    orders = db.scalars(
        select(PurchaseOrder)
        .where(PurchaseOrder.status == "PENDING_APPROVAL")
        .order_by(PurchaseOrder.confirmed_at, PurchaseOrder.po_no)
    )
    return {"items": [order_view(order) for order in orders]}


def get_audit(db: Session, user: AppUserView, po_no: str) -> dict[str, Any]:
    require_role(user, "manager", "admin")
    events = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.po_no == po_no)
        .order_by(AuditEvent.occurred_at, AuditEvent.event_id)
    ).all()
    if not events or (
        user.role == "manager" and not any(e.action == "CONFIRMED_PENDING" for e in events)
    ):
        raise AppError(404, "NOT_FOUND", "没有找到这个单号的记录，或你没有权限查看")
    return {
        "items": [
            {
                "event_id": event.event_id,
                "po_no": event.po_no,
                "action": event.action,
                "actor_id": event.actor_id,
                "actor_name": event.actor.name,
                "occurred_at": event.occurred_at,
                "suggested_total_cny": _money(event.suggested_total_cny),
                "current_total_cny": _money(event.current_total_cny),
                "decision_amount_cny": _money(event.decision_amount_cny),
                "data_synced_at": event.data_synced_at,
                "moa": _stored_moa(event.moa_cny, event.moa_effective_from),
                "reason": event.reason,
            }
            for event in events
        ]
    }


def void_stale_drafts(db: Session, new_synced_at: datetime, actor_id: str) -> int:
    cutoff = new_synced_at.astimezone(rules.BUSINESS_TZ).date()
    drafts = db.scalars(select(PurchaseOrder).where(PurchaseOrder.status == "DRAFT"))
    count = 0
    for draft in drafts:
        if draft.data_synced_at.astimezone(rules.BUSINESS_TZ).date() < cutoff:
            _void(db, draft, actor_id, "DATA_UPDATED")
            count += 1
    db.flush()
    return count


def _move_to_in_wms(db: Session, order: PurchaseOrder, actor_id: str) -> None:
    order.status = "IN_WMS"
    _event(db, order, "IN_WMS", actor_id)


def refresh_in_wms_status(db: Session, actor_id: str) -> int:
    orders = db.scalars(select(PurchaseOrder).where(PurchaseOrder.status.in_(IN_TRANSIT)))
    count = 0
    for order in orders:
        found = {line.sku for line in master.wms_lines_by_source_ref(db, order.po_no)}
        for line in order.lines:
            line.in_wms = line.sku in found
        if order.lines and not _lines_not_in_wms(order):
            # 模拟导入能核对在途，但不能代替经理审批。审批后同时记录入 WMS。
            if order.status == "PENDING_APPROVAL":
                order.wms_matched_by = order.wms_matched_by or actor_id
            else:
                _move_to_in_wms(db, order, actor_id)
                count += 1
        else:
            order.wms_matched_by = None
    db.flush()
    return count


def clear_all(db: Session) -> None:
    """清空采购订单、明细、序列和审计，由模拟事务控制提交。"""
    for model in (AuditEvent, PurchaseOrderLine, PurchaseOrder, PoNumberSequence):
        db.execute(delete(model))
    db.flush()
