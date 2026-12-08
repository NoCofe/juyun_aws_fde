"""主数据查询（C2、FR10.2、FR10.4、FR13.1、FR13.2、FR3.2、ADR-004、ADR-005）。"""

from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.masterdata import service
from app.masterdata.models import SyncLog


def test_wms_open_on_order_sums_open_lines(db: Session) -> None:
    totals = service.wms_open_on_order(db, ["P0105", "P0601", "P0402", "P0604", "P0101"])
    assert totals == {"P0105": 10, "P0601": 20, "P0402": 4, "P0604": 5, "P0101": 0}


def test_inserted_wms_line_increases_on_order_and_is_found_by_source_ref(db: Session) -> None:
    line = service.insert_wms_po_line(db, sku="P0101", qty=45, source_ref="QM-20261207-0001")
    second = service.insert_wms_po_line(db, sku="P0105", qty=4, source_ref="QM-20261207-0001")
    db.commit()

    assert line.wms_po_id == "PO-SIM-0001"
    assert second.wms_po_id == "PO-SIM-0002"
    assert line.supplier_id == "S01"
    assert line.status == "OPEN"
    assert service.wms_open_on_order(db, ["P0101", "P0105"]) == {"P0101": 45, "P0105": 14}
    refs = service.wms_lines_by_source_ref(db, "QM-20261207-0001")
    assert [(row.sku, row.qty) for row in refs] == [("P0101", 45), ("P0105", 4)]


def test_closed_wms_line_is_not_on_order(db: Session) -> None:
    service.insert_wms_po_line(db, sku="P0101", qty=9, source_ref="X", status="CLOSED")
    assert service.wms_open_on_order(db, ["P0101"]) == {"P0101": 0}


def test_insert_wms_line_rejects_unknown_product(db: Session) -> None:
    with pytest.raises(AppError) as error:
        service.insert_wms_po_line(db, sku="P9999", qty=1, source_ref="X")
    assert error.value.http_status == 404


def test_data_synced_at_is_earliest_row(db: Session) -> None:
    db.get(SyncLog, "PIM").synced_at = datetime.fromisoformat(  # type: ignore[union-attr]
        "2026-12-06T06:00:00+08:00"
    )
    db.commit()
    assert service.get_data_synced_at(db).isoformat() == "2026-12-06T06:00:00+08:00"


def test_check_date_does_not_follow_sync_time(db: Session) -> None:
    service.set_sync_time(db, datetime.fromisoformat("2026-12-08T06:00:00+08:00"), "admin")
    db.commit()

    assert service.get_data_synced_at(db).isoformat() == "2026-12-08T06:00:00+08:00"
    assert service.get_check_date(db) == date(2026, 12, 7)

    service.set_check_date(db, date(2026, 12, 8))
    db.commit()
    assert service.get_check_date(db) == date(2026, 12, 8)


def test_master_data_queries(db: Session) -> None:
    assert [s.supplier_id for s in service.list_suppliers_for_buyer(db, "B01")] == [
        "S01",
        "S02",
        "S03",
        "S04",
        "S06",
    ]
    assert [s.supplier_id for s in service.list_suppliers_for_buyer(db, "B02")] == ["S05"]
    assert service.get_supplier(db, "S05").supplier_name == "青禾收纳"  # type: ignore[union-attr]
    assert service.get_supplier(db, "S99") is None
    assert len(service.list_products(db, "S04")) == 5
    moas = service.list_moas(db, "S01")
    assert [(m.effective_from.isoformat(), m.moa_cny) for m in moas] == [
        ("2026-01-01", Decimal("8000.00")),
        ("2026-12-08", Decimal("9000.00")),
    ]
    inventory = service.get_inventory(db, ["P0101", "P0405"], date(2026, 12, 7))
    assert (inventory["P0101"].on_hand_qty, inventory["P0101"].max_qty) == (15, 60)
    assert service.get_sales_28d(db, ["P0101", "P0602"]) == {"P0101": 52, "P0602": 4}
