"""采购单模块的公开响应结构（C4/OpenAPI）。"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

OrderStatus = Literal[
    "DRAFT", "VOID", "SUBMITTED", "PENDING_APPROVAL", "APPROVED", "REJECTED", "IN_WMS"
]
LineType = Literal["REPLENISH", "TOP_UP"]
MoaOption = Literal["WAIT_NEXT_DAY", "NEGOTIATE_WAIVER", "REPORT_RISK"]
AuditAction = Literal[
    "GENERATED",
    "MODIFIED",
    "VOIDED",
    "CONFIRMED_SUBMITTED",
    "CONFIRMED_PENDING",
    "APPROVED",
    "REJECTED",
    "IN_WMS",
]


class Moa(BaseModel):
    moa_cny: str
    effective_from: date


class SupplierMoa(BaseModel):
    supplier_id: str
    supplier_name: str
    moa: Moa | None
    next_moa: Moa | None


class ReplenishmentTotals(BaseModel):
    total_cny: str
    meets_moa: bool
    gap_cny: str
    needs_approval: bool


class DraftReference(BaseModel):
    po_no: str
    version: int


class SupplierSummary(SupplierMoa, ReplenishmentTotals):
    moa: Moa
    next_action: Literal["VIEW_DRAFT", "VIEW_PLAN", "VIEW_OPTIONS"]
    draft: DraftReference | None


class NotReplenished(BaseModel):
    supplier_id: str
    sku: str
    product_name: str
    reason_code: Literal["ON_ORDER_SUFFICIENT", "SYSTEM_PO_IN_TRANSIT"]
    po_nos: list[str]
    reason: str


class ReplenishmentSnapshot(BaseModel):
    check_date: date
    data_synced_at: datetime
    data_stale: bool
    not_replenished: list[NotReplenished]


class Overview(ReplenishmentSnapshot):
    suppliers: list[SupplierSummary]
    moas_applied: list[SupplierMoa]


class PlanLine(BaseModel):
    sku: str
    product_name: str
    line_type: LineType
    qty: int
    unit_cost_cny: str
    amount_cny: str
    cover_ratio: str
    room_qty: int
    reason: str


class ExcludedProduct(BaseModel):
    sku: str
    product_name: str
    reason_code: Literal["DISCONTINUED"]


class Rejection(BaseModel):
    po_no: str
    reason: str


class Plan(SupplierMoa, ReplenishmentSnapshot, ReplenishmentTotals):
    lines: list[PlanLine]
    options: list[MoaOption]
    excluded: list[ExcludedProduct]
    last_rejection: Rejection | None


class OrderLine(PlanLine):
    suggested_qty: int
    in_wms: bool
    removable: bool


class Order(BaseModel):
    po_no: str
    supplier_id: str
    supplier_name: str
    buyer_id: str
    buyer_name: str
    approver_name: str | None
    check_date: date
    status: OrderStatus
    version: int
    suggested_total_cny: str
    current_total_cny: str
    decision_amount_cny: str
    moa: Moa
    max_reducible_cny: str | None
    data_synced_at: datetime
    lines: list[OrderLine]
    lines_not_in_wms: int
    void_reason: Literal["REPLACED", "DATA_UPDATED"] | None
    rejection_reason: str | None
    created_at: datetime
    confirmed_at: datetime | None
    decided_at: datetime | None


class OrderReminder(BaseModel):
    po_no: str
    lines_not_in_wms: int


class PendingApprovals(BaseModel):
    items: list[Order]


class OrderList(PendingApprovals):
    reminders: list[OrderReminder]


class AuditEvent(BaseModel):
    event_id: str
    po_no: str
    action: AuditAction
    actor_id: str
    actor_name: str
    occurred_at: datetime
    suggested_total_cny: str
    current_total_cny: str
    decision_amount_cny: str
    data_synced_at: datetime
    moa: Moa
    reason: str | None


class AuditList(BaseModel):
    items: list[AuditEvent]
