"""MasterData 的表（按业务文档 9.1 节和 test-data/data-requirements.md）。"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import AwareDateTime, Money

PRODUCT_STATUSES = ("ACTIVE", "DISCONTINUED")
WMS_LINE_STATUSES = ("OPEN", "CLOSED")
SYNC_SOURCES = ("WMS", "PIM", "UXPOS")


class Supplier(Base):
    __tablename__ = "supplier"

    supplier_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    supplier_name: Mapped[str] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(64))
    buyer_id: Mapped[str] = mapped_column(ForeignKey("app_user.user_id"), index=True)


class Product(Base):
    __tablename__ = "product"

    sku: Mapped[str] = mapped_column(String(16), primary_key=True)
    product_name: Mapped[str] = mapped_column(String(128))
    supplier_id: Mapped[str] = mapped_column(ForeignKey("supplier.supplier_id"), index=True)
    status: Mapped[str] = mapped_column(String(16))  # ACTIVE | DISCONTINUED
    unit_cost_cny: Mapped[Decimal] = mapped_column(Money())


class SupplierMoa(Base):
    """起订额。同一供应商同一生效日期只有一条（R-04）。"""

    __tablename__ = "supplier_moa"

    supplier_id: Mapped[str] = mapped_column(ForeignKey("supplier.supplier_id"), primary_key=True)
    effective_from: Mapped[date] = mapped_column(Date, primary_key=True)
    moa_cny: Mapped[Decimal] = mapped_column(Money())
    updated_by: Mapped[str | None] = mapped_column(String(32), nullable=True)


class InventorySnapshot(Base):
    """库存快照。on_order_qty 只用于核对，在途以 WMS 采购单行为准（ADR-004）。"""

    __tablename__ = "inventory_snapshot"

    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    sku: Mapped[str] = mapped_column(String(16), primary_key=True)
    warehouse_id: Mapped[str] = mapped_column(String(16))
    min_qty: Mapped[int] = mapped_column(Integer)
    max_qty: Mapped[int] = mapped_column(Integer)
    on_hand_qty: Mapped[int] = mapped_column(Integer)
    on_order_qty: Mapped[int] = mapped_column(Integer)


class WmsPoLine(Base):
    """WMS 采购单行。source_ref 是外部单号（本系统单号），用于判断是否已录入 WMS。"""

    __tablename__ = "wms_po_line"

    wms_po_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    sku: Mapped[str] = mapped_column(String(16), primary_key=True)
    supplier_id: Mapped[str] = mapped_column(String(16), index=True)
    qty: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))  # OPEN | CLOSED
    source_ref: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)


class Sales28d(Base):
    __tablename__ = "sales_28d"

    sku: Mapped[str] = mapped_column(String(16), primary_key=True)
    period: Mapped[str] = mapped_column(String(32))
    qty_sold_28d: Mapped[int] = mapped_column(Integer)


class SyncLog(Base):
    """三个来源系统（WMS、PIM、UXPOS）的数据同步时间；数据截至时间取最早一行。"""

    __tablename__ = "sync_log"

    source_system: Mapped[str] = mapped_column(String(16), primary_key=True)
    synced_at: Mapped[datetime] = mapped_column(AwareDateTime())
    updated_by: Mapped[str | None] = mapped_column(String(32), nullable=True)


class CheckDate(Base):
    """检查日（业务日期），与数据同步时间分开保存（ADR-005）。只有 id=1 一行。"""

    __tablename__ = "check_date"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    check_date: Mapped[date] = mapped_column(Date)
