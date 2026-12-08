"""建表齐全、金额读回仍为 Decimal、时间保留时区（FR14.1、NFR2）。"""

from datetime import datetime
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIR
from app.db.session import get_engine
from app.masterdata.models import Product, Supplier, SyncLog

U1_TABLES = {
    "app_user",
    "session",
    "supplier",
    "product",
    "supplier_moa",
    "inventory_snapshot",
    "wms_po_line",
    "sales_28d",
    "sync_log",
    "check_date",
}


def test_migration_creates_all_u1_tables(empty_db_url: str) -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    command.upgrade(config, "head")

    tables = set(inspect(get_engine()).get_table_names())
    assert tables >= U1_TABLES
    assert "alembic_version" in tables


def test_money_reads_back_as_exact_decimal(empty_db_url: str) -> None:
    from app.db.base import Base

    Base.metadata.create_all(get_engine())
    with Session(get_engine()) as db:
        db.add(Supplier(supplier_id="S99", supplier_name="测试", category="x", buyer_id="B01"))
        db.add(
            Product(
                sku="P9901",
                product_name="测试商品",
                supplier_id="S99",
                status="ACTIVE",
                unit_cost_cny=Decimal("0.10") + Decimal("0.20"),
            )
        )
        db.add(
            SyncLog(
                source_system="WMS", synced_at=datetime.fromisoformat("2026-12-07T06:00:00+08:00")
            )
        )
        db.commit()

    with Session(get_engine()) as db:
        cost = db.scalars(select(Product.unit_cost_cny)).one()
        synced_at = db.scalars(select(SyncLog.synced_at)).one()

    assert isinstance(cost, Decimal)
    assert cost == Decimal("0.30")
    assert str(cost) == "0.30"
    assert synced_at.isoformat() == "2026-12-07T06:00:00+08:00"


def test_money_rejects_float(empty_db_url: str) -> None:
    from app.db.base import Base

    Base.metadata.create_all(get_engine())
    with Session(get_engine()) as db:
        db.add(Supplier(supplier_id="S99", supplier_name="测试", category="x", buyer_id="B01"))
        db.add(
            Product(
                sku="P9901",
                product_name="测试商品",
                supplier_id="S99",
                status="ACTIVE",
                unit_cost_cny=0.3,  # type: ignore[arg-type]
            )
        )
        with pytest.raises(Exception, match="浮点数"):
            db.commit()
