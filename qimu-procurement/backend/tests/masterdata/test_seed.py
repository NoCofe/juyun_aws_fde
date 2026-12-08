"""导入后行数和关键值、恢复初始数据（FR14.1、FR14.3、FR13.3）。"""

from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.identity.models import AppUser
from app.identity.security import verify_password
from app.masterdata.models import (
    CheckDate,
    InventorySnapshot,
    Product,
    Sales28d,
    Supplier,
    SupplierMoa,
    SyncLog,
    WmsPoLine,
)
from app.seed.loader import reset_initial_data
from tests.conftest import TEST_PASSWORD

EXPECTED_COUNTS = {
    Product: 23,
    Supplier: 6,
    SupplierMoa: 7,
    InventorySnapshot: 23,
    WmsPoLine: 4,
    AppUser: 4,
    SyncLog: 3,
    Sales28d: 23,
    CheckDate: 1,
}


def _counts(db: Session) -> dict[type, int]:
    return {
        model: db.scalar(select(func.count()).select_from(model)) or 0 for model in EXPECTED_COUNTS
    }


def test_seed_row_counts(db: Session) -> None:
    assert _counts(db) == EXPECTED_COUNTS


def test_seed_key_values(db: Session) -> None:
    assert db.get(Product, "P0405").status == "DISCONTINUED"  # type: ignore[union-attr]
    assert db.get(Supplier, "S05").buyer_id == "B02"  # type: ignore[union-attr]
    assert db.get(Product, "P0301").unit_cost_cny == Decimal("2600.00")  # type: ignore[union-attr]

    users = {user.user_id: user for user in db.scalars(select(AppUser))}
    assert {uid: user.role for uid, user in users.items()} == {
        "B01": "buyer",
        "B02": "buyer",
        "M01": "manager",
        "admin": "admin",
    }
    assert users["B01"].name == "林悦"
    assert TEST_PASSWORD not in users["B01"].password_hash
    assert verify_password(TEST_PASSWORD, users["B01"].password_hash)

    inventory = db.scalars(select(InventorySnapshot).where(InventorySnapshot.sku == "P0105")).one()
    assert inventory.warehouse_id == "DC01"
    assert inventory.snapshot_date.isoformat() == "2026-12-07"
    assert {log.synced_at.isoformat() for log in db.scalars(select(SyncLog))} == {
        "2026-12-07T06:00:00+08:00"
    }


def test_reset_restores_initial_data(db: Session) -> None:
    product = db.get(Product, "P0101")
    assert product is not None
    product.unit_cost_cny = Decimal("1.00")
    db.add(WmsPoLine(wms_po_id="PO-X", supplier_id="S01", sku="P0101", qty=5, status="OPEN"))
    db.delete(db.get(Supplier, "S06"))  # type: ignore[arg-type]
    db.commit()

    reset_initial_data(db)

    assert _counts(db) == EXPECTED_COUNTS
    assert db.get(Product, "P0101").unit_cost_cny == Decimal("120.00")  # type: ignore[union-attr]
    assert db.get(WmsPoLine, ("PO-X", "P0101")) is None
