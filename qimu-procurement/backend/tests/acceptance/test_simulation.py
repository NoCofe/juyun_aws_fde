"""补充验证 FR13 的权限、恢复和同步边界；不计入 22 个业务场景。"""

from datetime import datetime

import pytest

from tests.acceptance.conftest import ADMIN, BUYER, MANAGER, ProcurementHttp


@pytest.mark.parametrize("user", [None, BUYER, MANAGER])
def test_all_simulation_routes_require_admin(api: ProcurementHttp, user: str | None) -> None:
    for method, path, payload in (
        ("GET", "state", None),
        ("POST", "sync", {"synced_at": "2026-12-08T06:00:00+08:00"}),
        ("PUT", "check-date", {"check_date": "2026-12-08"}),
        ("POST", "wms-po-lines", {"sku": "P0101", "qty": 10, "source_ref": "EXTERNAL"}),
        ("POST", "reset", None),
    ):
        value = api.result(
            method,
            f"/simulation/{path}",
            user=user,
            payload=payload,
            expected_status=401 if user is None else 403,
        )
        assert set(value) == {"error"}
        assert value["error"]["details"] == {}


def test_reset_requires_json_even_without_body(api: ProcurementHttp) -> None:
    draft = api.create("S01")
    api.request("POST", "/simulation/reset", user=ADMIN, content_type=None, expected_status=400)
    assert api.order(draft["po_no"]) == draft


def test_reset_restores_time_wms_orders_and_audit_without_logging_admin_out(
    api: ProcurementHttp,
) -> None:
    initial = api.result("GET", "/simulation/state", user=ADMIN)
    overview = api.overview()
    order = api.confirm(api.create("S01"))
    api.sync()
    matching = next(line for line in order["lines"] if line["sku"] == "P0101")
    imported = api.import_wms(order, matching)
    assert imported["wms_po_id"] == "PO-SIM-0001"
    assert imported["supplier_id"] == "S01"
    state = api.result(
        "PUT", "/simulation/check-date", user=ADMIN, payload={"check_date": "2026-12-09"}
    )
    assert state["check_date"] == "2026-12-09"
    assert datetime.fromisoformat(state["data_synced_at"]) == datetime.fromisoformat(
        "2026-12-08T06:00:00+08:00"
    )
    assert api.result("POST", "/simulation/reset", user=ADMIN) == initial
    assert api.result("GET", "/simulation/state", user=ADMIN) == initial
    assert api.overview() == overview
    assert api.result("GET", "/purchase-orders")["items"] == []
    api.request("GET", f"/audit?po_no={order['po_no']}", user=ADMIN, expected_status=404)
    next_order = api.confirm(api.create("S01"))
    assert next_order["po_no"] == order["po_no"]
    assert api.import_wms(next_order, matching)["wms_po_id"] == "PO-SIM-0001"


def test_sync_requires_timezone_and_compares_shanghai_calendar_dates(api: ProcurementHttp) -> None:
    order = api.create("S01")
    start = api.result("GET", "/simulation/state", user=ADMIN)
    api.request(
        "POST",
        "/simulation/sync",
        user=ADMIN,
        expected_status=400,
        payload={"synced_at": "2026-12-08T06:00:00"},
    )
    assert api.result("GET", "/simulation/state", user=ADMIN) == start
    # UTC 16:00 已是上海次日 00:00；不能按 UTC 的日期判定。
    assert api.sync("2026-12-07T16:00:00Z")["voided_drafts"] == 1
    assert api.order(order["po_no"])["void_reason"] == "DATA_UPDATED"


def test_same_day_sync_keeps_draft_but_prevents_confirming_stale_data(
    api: ProcurementHttp,
) -> None:
    draft = api.create("S01")
    assert api.sync("2026-12-07T08:00:00+08:00")["voided_drafts"] == 0
    assert api.order(draft["po_no"])["status"] == "DRAFT"
    error = api.result(
        "POST",
        f"/purchase-orders/{draft['po_no']}/confirm",
        expected_status=409,
        payload={"version": draft["version"]},
    )["error"]
    assert error["code"] == "DRAFT_INVALID"
    assert error["details"]["reason"] == "DATA_RESYNCED"
