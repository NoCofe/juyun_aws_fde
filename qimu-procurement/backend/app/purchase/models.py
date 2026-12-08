"""采购单、日期序列及不可变审计快照。"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import AwareDateTime, Money
from app.identity.models import AppUser
from app.masterdata.models import Supplier


class PurchaseOrder(Base):
    __tablename__ = "purchase_order"
    __table_args__ = (Index("ix_po_supplier_buyer_date", "supplier_id", "buyer_id", "check_date"),)

    po_no: Mapped[str] = mapped_column(String(32), primary_key=True)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("supplier.supplier_id"))
    buyer_id: Mapped[str] = mapped_column(ForeignKey("app_user.user_id"), index=True)
    check_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), index=True)
    version: Mapped[int]
    suggested_total_cny: Mapped[Decimal] = mapped_column(Money())
    current_total_cny: Mapped[Decimal] = mapped_column(Money())
    decision_amount_cny: Mapped[Decimal] = mapped_column(Money())
    moa_cny: Mapped[Decimal] = mapped_column(Money())
    moa_effective_from: Mapped[date] = mapped_column(Date)
    data_synced_at: Mapped[datetime] = mapped_column(AwareDateTime())
    created_at: Mapped[datetime] = mapped_column(AwareDateTime())
    confirmed_at: Mapped[datetime | None] = mapped_column(AwareDateTime())
    decided_at: Mapped[datetime | None] = mapped_column(AwareDateTime())
    approver_id: Mapped[str | None] = mapped_column(ForeignKey("app_user.user_id"))
    wms_matched_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.user_id"))
    void_reason: Mapped[str | None] = mapped_column(String(20))
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    assistant_generation_question: Mapped[str | None] = mapped_column(Text)

    supplier: Mapped[Supplier] = relationship(lazy="joined")
    buyer: Mapped[AppUser] = relationship(foreign_keys=[buyer_id], lazy="joined")
    approver: Mapped[AppUser | None] = relationship(foreign_keys=[approver_id], lazy="joined")
    lines: Mapped[list["PurchaseOrderLine"]] = relationship(
        cascade="all, delete-orphan", order_by="PurchaseOrderLine.position", lazy="selectin"
    )


class PurchaseOrderLine(Base):
    __tablename__ = "purchase_order_line"

    po_no: Mapped[str] = mapped_column(ForeignKey("purchase_order.po_no"), primary_key=True)
    sku: Mapped[str] = mapped_column(ForeignKey("product.sku"), primary_key=True)
    product_name: Mapped[str] = mapped_column(String(128))
    position: Mapped[int]
    line_type: Mapped[str] = mapped_column(String(12))
    suggested_qty: Mapped[int]
    room_qty: Mapped[int]
    qty: Mapped[int]
    unit_cost_cny: Mapped[Decimal] = mapped_column(Money())
    amount_cny: Mapped[Decimal] = mapped_column(Money())
    cover_ratio: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(Text)
    in_wms: Mapped[bool]


class PoNumberSequence(Base):
    __tablename__ = "po_number_sequence"

    check_date: Mapped[date] = mapped_column(Date, primary_key=True)
    last_seq: Mapped[int]


class AuditEvent(Base):
    __tablename__ = "audit_event"

    event_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    po_no: Mapped[str] = mapped_column(ForeignKey("purchase_order.po_no"), index=True)
    action: Mapped[str] = mapped_column(String(32))
    actor_id: Mapped[str] = mapped_column(ForeignKey("app_user.user_id"))
    occurred_at: Mapped[datetime] = mapped_column(AwareDateTime())
    suggested_total_cny: Mapped[Decimal] = mapped_column(Money())
    current_total_cny: Mapped[Decimal] = mapped_column(Money())
    decision_amount_cny: Mapped[Decimal] = mapped_column(Money())
    data_synced_at: Mapped[datetime] = mapped_column(AwareDateTime())
    moa_cny: Mapped[Decimal] = mapped_column(Money())
    moa_effective_from: Mapped[date] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(Text)

    actor: Mapped[AppUser] = relationship(lazy="joined")
