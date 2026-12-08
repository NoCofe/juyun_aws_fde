"""额外回归：写事务的并发行为、幂等、同步及配置缺失。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIR
from app.db.session import get_engine
from app.masterdata.models import SupplierMoa
from app.masterdata.service import set_sync_time

ROOT = "/api/v1"
ORDERS = f"{ROOT}/purchase-orders"
PLAN = f"{ROOT}/replenishment/suppliers"
JSON = {"Content-Type": "application/json"}


def draft(client: TestClient, supplier_id: str) -> dict:
    response = client.post(f"{ORDERS}/drafts", json={"supplier_id": supplier_id})
    assert response.status_code == 201, response.text
    return response.json()


def test_missing_moa_does_not_break_other_suppliers(client: TestClient, db: Session, login) -> None:
    db.execute(delete(SupplierMoa).where(SupplierMoa.supplier_id == "S01"))
    db.commit()
    login("B01")
    overview = client.get(f"{ROOT}/replenishment/overview")
    assert overview.status_code == 200
    result = overview.json()
    missing = next(item for item in result["moas_applied"] if item["supplier_id"] == "S01")
    assert missing["moa"] is None
    assert "S02" in {item["supplier_id"] for item in result["suppliers"]}
    assert "S01" not in {item["supplier_id"] for item in result["suppliers"]}

    plan = client.get(f"{PLAN}/S01/plan")
    assert plan.status_code == 200
    assert plan.json()["lines"] == []
    assert plan.json()["moa"] is None

    blocked = client.post(f"{ORDERS}/drafts", json={"supplier_id": "S01"})
    assert blocked.status_code == 422
    assert blocked.json()["error"]["details"]["reason"] == "MOA_NOT_CONFIGURED"

    order = draft(client, "S03")
    db.execute(delete(SupplierMoa).where(SupplierMoa.supplier_id == "S03"))
    db.commit()
    blocked = client.post(f"{ORDERS}/{order['po_no']}/confirm", json={"version": 1})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["reason"] == "BELOW_MOA"


def test_concurrent_drafts_leave_one_current(client: TestClient, login) -> None:
    login("B01")
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(lambda _: draft(client, "S01"), range(2))
    ids = {first["po_no"], second["po_no"]}
    orders = client.get(ORDERS).json()["items"]
    assert {order["po_no"] for order in orders} == ids
    assert [(order["status"], order["void_reason"]) for order in orders] == [
        ("DRAFT", None),
        ("VOID", "REPLACED"),
    ]


def test_concurrent_confirm_records_single_event(client: TestClient, login) -> None:
    login("B01")
    order = draft(client, "S01")
    po_no = order["po_no"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda _: client.post(f"{ORDERS}/{po_no}/confirm", json={"version": 1}), range(2)
            )
        )
    assert all(result.status_code == 200 for result in results)
    assert results[0].json() == results[1].json()
    login("admin")
    audit = client.get(f"{ROOT}/audit", params={"po_no": po_no})
    assert [item["action"] for item in audit.json()["items"]] == [
        "GENERATED",
        "CONFIRMED_SUBMITTED",
    ]


def test_confirm_replay_preserves_later_approval(client: TestClient, login) -> None:
    login("B01")
    order = draft(client, "S03")
    po_no = order["po_no"]
    assert client.post(f"{ORDERS}/{po_no}/confirm", json={"version": 1}).json()["status"] == (
        "PENDING_APPROVAL"
    )
    login("M01")
    approved = client.post(f"{ROOT}/approvals/{po_no}/approve", headers=JSON)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    assert approved.json()["approver_name"] == "陈思远"

    login("B01")
    replay = client.post(f"{ORDERS}/{po_no}/confirm", json={"version": 1})
    assert replay.status_code == 200
    assert replay.json() == approved.json()

    login("M01")
    audit = client.get(f"{ROOT}/audit", params={"po_no": po_no})
    assert [item["action"] for item in audit.json()["items"]] == [
        "GENERATED",
        "CONFIRMED_PENDING",
        "APPROVED",
    ]


def test_same_day_resync_invalidates_without_voiding(
    client: TestClient, db: Session, login
) -> None:
    login("B01")
    order = draft(client, "S01")
    set_sync_time(db, datetime.fromisoformat("2026-12-07T10:00:00+08:00"))
    db.commit()

    result = client.post(f"{ORDERS}/{order['po_no']}/confirm", json={"version": 1})
    assert result.status_code == 409
    assert result.json()["error"]["details"]["reason"] == "DATA_RESYNCED"
    assert client.get(f"{ORDERS}/{order['po_no']}").json()["status"] == "DRAFT"


def test_purchase_migration_upgrade_and_downgrade(empty_db_url: str) -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    purchase_tables = {"purchase_order", "purchase_order_line", "po_number_sequence", "audit_event"}
    command.upgrade(config, "head")
    assert purchase_tables <= set(inspect(get_engine()).get_table_names())
    command.downgrade(config, "0001_core")
    tables = set(inspect(get_engine()).get_table_names())
    assert purchase_tables.isdisjoint(tables)
    assert "supplier" in tables and "app_user" in tables
    command.upgrade(config, "head")
    assert purchase_tables <= set(inspect(get_engine()).get_table_names())


def test_wms_import_does_not_bypass_manager_approval(client: TestClient, login) -> None:
    login("B01")
    order = draft(client, "S03")
    po_no = order["po_no"]
    assert client.post(f"{ORDERS}/{po_no}/confirm", json={"version": 1}).json()["status"] == (
        "PENDING_APPROVAL"
    )

    login("admin")
    for line in order["lines"]:
        result = client.post(
            f"{ROOT}/simulation/wms-po-lines",
            json={"sku": line["sku"], "qty": line["qty"], "source_ref": po_no},
        )
        assert result.status_code == 201, result.text

    login("M01")
    pending = client.get(f"{ROOT}/approvals/pending").json()["items"]
    assert len(pending) == 1
    assert pending[0]["status"] == "PENDING_APPROVAL"
    assert pending[0]["lines_not_in_wms"] == 0

    approved = client.post(f"{ROOT}/approvals/{po_no}/approve", headers=JSON)
    assert approved.status_code == 200
    assert approved.json()["status"] == "IN_WMS"
    audit = client.get(f"{ROOT}/audit", params={"po_no": po_no})
    assert [(item["action"], item["actor_id"]) for item in audit.json()["items"]] == [
        ("GENERATED", "B01"),
        ("CONFIRMED_PENDING", "B01"),
        ("APPROVED", "M01"),
        ("IN_WMS", "admin"),
    ]
    login("B01")
    replay = client.post(f"{ORDERS}/{po_no}/confirm", json={"version": 1})
    assert replay.status_code == 200
    assert replay.json()["status"] == "IN_WMS"
