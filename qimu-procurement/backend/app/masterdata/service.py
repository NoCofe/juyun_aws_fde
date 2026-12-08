"""契约 C2 的主数据函数（U1 提供，U3、U4 使用）。

所有函数的第一个参数是当前请求的 ORM 会话 db（来自 app.db.session.get_db）。
写操作只 flush，不 commit，由调用方在整个操作完成后提交；reset_initial_data 例外，
它重建表后自己提交。
"""

import re
from collections.abc import Iterable
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.masterdata.models import (
    WMS_LINE_STATUSES,
    CheckDate,
    InventorySnapshot,
    Product,
    Sales28d,
    Supplier,
    SupplierMoa,
    SyncLog,
    WmsPoLine,
)
from app.seed import loader

CHECK_DATE_ID = 1
SIMULATED_WMS_PREFIX = "PO-SIM-"
_SIMULATED_WMS_ID = re.compile(r"^PO-SIM-(\d+)$")


def get_check_date(db: Session) -> date:
    row = db.get(CheckDate, CHECK_DATE_ID)
    if row is None:
        raise AppError(500, "DATA_NOT_INITIALIZED", "检查日未设置，请先恢复初始数据")
    return row.check_date


def get_data_synced_at(db: Session) -> datetime:
    """数据截至时间：SyncLog 三行中最早的 synced_at。"""
    times = list(db.scalars(select(SyncLog.synced_at)))
    if not times:
        raise AppError(500, "DATA_NOT_INITIALIZED", "数据同步时间未设置，请先恢复初始数据")
    return min(times)


def list_suppliers_for_buyer(db: Session, user_id: str) -> list[Supplier]:
    query = select(Supplier).where(Supplier.buyer_id == user_id).order_by(Supplier.supplier_id)
    return list(db.scalars(query))


def get_supplier(db: Session, supplier_id: str) -> Supplier | None:
    return db.get(Supplier, supplier_id)


def list_products(db: Session, supplier_id: str) -> list[Product]:
    query = select(Product).where(Product.supplier_id == supplier_id).order_by(Product.sku)
    return list(db.scalars(query))


def list_moas(db: Session, supplier_id: str) -> list[SupplierMoa]:
    query = (
        select(SupplierMoa)
        .where(SupplierMoa.supplier_id == supplier_id)
        .order_by(SupplierMoa.effective_from)
    )
    return list(db.scalars(query))


def get_inventory(
    db: Session, skus: Iterable[str], snapshot_date: date
) -> dict[str, InventorySnapshot]:
    query = select(InventorySnapshot).where(
        InventorySnapshot.snapshot_date == snapshot_date,
        InventorySnapshot.sku.in_(list(skus)),
    )
    return {row.sku: row for row in db.scalars(query)}


def wms_open_on_order(db: Session, skus: Iterable[str]) -> dict[str, int]:
    """OPEN 状态的 WMS 采购单行按商品合计（ADR-004）。没有在途的商品返回 0。"""
    sku_list = list(skus)
    query = (
        select(WmsPoLine.sku, func.sum(WmsPoLine.qty))
        .where(WmsPoLine.status == "OPEN", WmsPoLine.sku.in_(sku_list))
        .group_by(WmsPoLine.sku)
    )
    totals = {sku: int(total) for sku, total in db.execute(query)}
    return {sku: totals.get(sku, 0) for sku in sku_list}


def wms_lines_by_source_ref(db: Session, source_ref: str) -> list[WmsPoLine]:
    query = (
        select(WmsPoLine)
        .where(WmsPoLine.source_ref == source_ref)
        .order_by(WmsPoLine.wms_po_id, WmsPoLine.sku)
    )
    return list(db.scalars(query))


def get_sales_28d(db: Session, skus: Iterable[str]) -> dict[str, int]:
    query = select(Sales28d).where(Sales28d.sku.in_(list(skus)))
    return {row.sku: row.qty_sold_28d for row in db.scalars(query)}


def set_sync_time(db: Session, synced_at: datetime, updated_by: str | None = None) -> None:
    """三行同步记录一次统一设置（FR13.1）。检查日不随之改变（ADR-005）。"""
    if synced_at.tzinfo is None:
        raise AppError(400, "BAD_REQUEST", "同步时间必须带时区，例如 2026-12-08T06:00:00+08:00")
    rows = list(db.scalars(select(SyncLog)))
    if not rows:
        raise AppError(500, "DATA_NOT_INITIALIZED", "数据同步时间未设置，请先恢复初始数据")
    for row in rows:
        row.synced_at = synced_at
        row.updated_by = updated_by
    db.flush()


def set_check_date(db: Session, check_date: date) -> None:
    row = db.get(CheckDate, CHECK_DATE_ID)
    if row is None:
        db.add(CheckDate(id=CHECK_DATE_ID, check_date=check_date))
    else:
        row.check_date = check_date
    db.flush()


def insert_wms_po_line(
    db: Session,
    *,
    sku: str,
    qty: int,
    source_ref: str,
    wms_po_id: str | None = None,
    status: str = "OPEN",
) -> WmsPoLine:
    """模拟采购员在 WMS 录单（FR13.2）。供应商按商品查出；单号缺省生成 PO-SIM-NNNN。"""
    if qty <= 0:
        raise AppError(400, "BAD_REQUEST", "数量必须是正整数")
    if status not in WMS_LINE_STATUSES:
        raise AppError(400, "BAD_REQUEST", "状态只能是 OPEN 或 CLOSED")
    if not source_ref:
        raise AppError(400, "BAD_REQUEST", "外部单号不能为空")
    product = db.get(Product, sku)
    if product is None:
        raise AppError(404, "NOT_FOUND", f"商品 {sku} 不存在")
    po_id = wms_po_id or _next_simulated_wms_id(db)
    if db.get(WmsPoLine, (po_id, sku)) is not None:
        raise AppError(409, "INVALID_STATE", f"WMS 采购单 {po_id} 已有商品 {sku} 的行")
    line = WmsPoLine(
        wms_po_id=po_id,
        sku=sku,
        supplier_id=product.supplier_id,
        qty=qty,
        status=status,
        source_ref=source_ref,
    )
    db.add(line)
    db.flush()
    return line


def _next_simulated_wms_id(db: Session) -> str:
    query = select(WmsPoLine.wms_po_id).where(WmsPoLine.wms_po_id.like(f"{SIMULATED_WMS_PREFIX}%"))
    numbers = [
        int(match.group(1))
        for po_id in db.scalars(query)
        if (match := _SIMULATED_WMS_ID.match(po_id))
    ]
    return f"{SIMULATED_WMS_PREFIX}{max(numbers, default=0) + 1:04d}"


def reset_initial_data(db: Session) -> None:
    """恢复初始数据：重建全部已登记的表并重新导入 test-data（FR13.3），已提交。"""
    loader.reset_initial_data(db)
