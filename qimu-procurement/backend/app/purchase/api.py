"""U3 HTTP 入口（C4），业务动作与审计在同一个数据库事务提交。"""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.identity.deps import current_user
from app.identity.service import AppUserView
from app.purchase import schemas, service

router = APIRouter(tags=["采购单"])

Db = Annotated[Session, Depends(get_db)]
User = Annotated[AppUserView, Depends(current_user)]
PositiveInt = Annotated[int, Field(strict=True, ge=1)]
Sku = Annotated[str, Field(min_length=1, max_length=16)]


class SupplierRequest(BaseModel):
    supplier_id: Annotated[str, Field(min_length=1, max_length=16)]


class TopUpRequest(BaseModel):
    sku: Sku


class VersionRequest(BaseModel):
    version: PositiveInt


class QuantityChange(BaseModel):
    sku: Sku
    qty: PositiveInt


class PatchRequest(VersionRequest):
    lines: list[QuantityChange] = Field(default_factory=list)
    remove: list[Sku] = Field(default_factory=list)


class RejectRequest(BaseModel):
    reason: str = Field(default="", max_length=4000)


@router.get("/replenishment/overview")
def overview(db: Db, user: User) -> schemas.Overview:
    return schemas.Overview.model_validate(service.get_overview(db, user))


@router.get("/replenishment/suppliers/{supplier_id}/plan")
def plan(supplier_id: str, db: Db, user: User) -> schemas.Plan:
    return schemas.Plan.model_validate(service.get_plan(db, user, supplier_id))


@router.post("/replenishment/suppliers/{supplier_id}/top-up-check")
def top_up_check(supplier_id: str, body: TopUpRequest, db: Db, user: User) -> dict[str, bool]:
    return service.check_top_up(db, user, supplier_id, body.sku)


@router.post("/purchase-orders/drafts", status_code=201)
def create_draft(body: SupplierRequest, db: Db, user: User) -> schemas.Order:
    order = service.create_draft(db, user, body.supplier_id)
    result = schemas.Order.model_validate(service.order_view(order))
    db.commit()
    return result


@router.get("/purchase-orders")
def orders(db: Db, user: User, status: str | None = None) -> schemas.OrderList:
    return schemas.OrderList.model_validate(service.get_orders(db, user, status))


@router.get("/purchase-orders/{po_no}")
def order_detail(po_no: str, db: Db, user: User) -> schemas.Order:
    return schemas.Order.model_validate(service.order_view(service.get_order(db, user, po_no)))


@router.patch("/purchase-orders/{po_no}/lines")
def update_lines(po_no: str, body: PatchRequest, db: Db, user: User) -> schemas.Order:
    order = service.update_lines(
        db, user, po_no, body.version, [(line.sku, line.qty) for line in body.lines], body.remove
    )
    result = schemas.Order.model_validate(service.order_view(order))
    db.commit()
    return result


@router.post("/purchase-orders/{po_no}/confirm")
def confirm(po_no: str, body: VersionRequest, db: Db, user: User) -> schemas.Order:
    order = service.confirm_order(db, user, po_no, body.version)
    result = schemas.Order.model_validate(service.order_view(order))
    db.commit()
    return result


@router.get("/approvals/pending")
def pending(db: Db, user: User) -> schemas.PendingApprovals:
    return schemas.PendingApprovals.model_validate(service.get_pending(db, user))


@router.post("/approvals/{po_no}/approve")
def approve(po_no: str, db: Db, user: User) -> schemas.Order:
    order = service.decide_order(db, user, po_no, approved=True)
    result = schemas.Order.model_validate(service.order_view(order))
    db.commit()
    return result


@router.post("/approvals/{po_no}/reject")
def reject(po_no: str, body: RejectRequest, db: Db, user: User) -> schemas.Order:
    order = service.decide_order(db, user, po_no, approved=False, reason=body.reason)
    result = schemas.Order.model_validate(service.order_view(order))
    db.commit()
    return result


@router.get("/audit")
def audit(po_no: str, db: Db, user: User) -> schemas.AuditList:
    return schemas.AuditList.model_validate(service.get_audit(db, user, po_no))
