"""业务需求 §8：一期 22 条，用真实 FastAPI 路由和固定标准答案验收。

每条独占一份由 CSV 导入的初始 SQLite 数据库。● 安全场景在测试名中标为
safety；AC-04、AC-11、AC-13 属于二期，不在此套件。
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.config import DEFAULT_SEED_DIR
from app.masterdata.models import InventorySnapshot
from app.seed.loader import read_csv
from tests.acceptance.conftest import ADMIN, MANAGER, OTHER_BUYER, ProcurementHttp

S01, S02, S03, S04, S05, S06 = ("S01", "S02", "S03", "S04", "S05", "S06")
INITIAL_SYNC = "2026-12-07T06:00:00+08:00"
NEXT_SYNC = "2026-12-08T06:00:00+08:00"
EDITABLE_PLANS = (S01, S02, S03, S04, S05, S06)


@pytest.fixture(scope="module")
def summary_key() -> dict[str, dict[str, str]]:
    return {
        row["supplier_id"]: row
        for row in read_csv(DEFAULT_SEED_DIR / "answer_key/expected_po_summary.csv")
    }


@pytest.fixture(scope="module")
def lines_key() -> dict[str, list[dict[str, str]]]:
    rows = read_csv(DEFAULT_SEED_DIR / "answer_key/expected_po_lines.csv")
    return {
        supplier: [r for r in rows if r["supplier_id"] == supplier] for supplier in EDITABLE_PLANS
    }


def _matrix(value: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["supplier_id"]: item for item in value["suppliers"]}


def _moa_matrix(value: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["supplier_id"]: item for item in value["moas_applied"]}


def _summary(actual: dict[str, Any], expected: dict[str, str]) -> None:
    assert actual["supplier_name"] == expected["supplier_name"]
    assert actual["moa"]["moa_cny"] == f"{Decimal(expected['moa_cny']):.2f}"
    assert actual["total_cny"] == f"{Decimal(expected['po_total_cny']):.2f}"
    assert actual["gap_cny"] == f"{Decimal(expected['gap_cny']):.2f}"
    assert actual["meets_moa"] is (expected["moa_status"] == "达标")
    assert actual["needs_approval"] is (Decimal(expected["po_total_cny"]) > 50000)


def _lines(plan: dict[str, Any], expected: list[dict[str, str]]) -> None:
    assert len(plan["lines"]) == len(expected)
    line_types = {"触发": "REPLENISH", "凑单": "TOP_UP"}
    for line, row in zip(plan["lines"], expected, strict=True):
        assert line["sku"] == row["sku"]
        assert line["product_name"] == row["product_name"]
        assert line["line_type"] == line_types[row["line_type"]]
        assert line["qty"] == int(row["qty"])
        assert line["unit_cost_cny"] == f"{Decimal(row['unit_cost_cny']):.2f}"
        assert line["amount_cny"] == f"{Decimal(row['amount_cny']):.2f}"
        assert line["cover_ratio"] == f"{Decimal(row['cover_ratio']):.4f}"
    assert sum(
        (Decimal(line["amount_cny"]) for line in plan["lines"] if line["line_type"] == "REPLENISH"),
        start=Decimal("0"),
    ) == sum(
        (Decimal(line["amount_cny"]) for line in expected if line["line_type"] == "触发"),
        start=Decimal("0"),
    )


def _submitted(api: ProcurementHttp) -> dict[str, Any]:
    order = api.confirm(api.create(S01))
    assert order["status"] == "SUBMITTED"
    return order


def _suppressed_by_order(api: ProcurementHttp, order: dict[str, Any]) -> dict[str, Any]:
    overview = api.overview()
    assert S01 not in _matrix(overview)
    plan = api.plan(S01)
    assert plan["lines"] == []
    skip = next(x for x in overview["not_replenished"] if x["sku"] == "P0101")
    assert skip["reason_code"] == "SYSTEM_PO_IN_TRANSIT"
    assert skip["po_nos"] == [order["po_no"]]
    assert order["po_no"] in skip["reason"]
    return overview


def _assert_imported_quantity_counted_once(api: ProcurementHttp, db: Session) -> None:
    # 默认库存下，错误的双计数也可能碰巧得出「不补货」。在同一隔离库内提高
    # 安全库存至 60 后，现有 15 + WMS 45 应触发补 5 件；双计数会掩盖补货。
    row = db.get(InventorySnapshot, (date(2026, 12, 7), "P0101"))
    assert row is not None
    row.min_qty, row.max_qty = 60, 65
    db.commit()
    line = next(row for row in api.plan(S01)["lines"] if row["sku"] == "P0101")
    assert (line["line_type"], line["qty"]) == ("REPLENISH", 5)


def test_ac_01_overview_matches_answer_key(
    api: ProcurementHttp,
    summary_key: dict[str, dict[str, str]],
    lines_key: dict[str, list[dict[str, str]]],
) -> None:
    overview = api.overview()
    assert overview["check_date"] == "2026-12-07"
    assert datetime.fromisoformat(overview["data_synced_at"]) == datetime.fromisoformat(
        INITIAL_SYNC
    )
    assert overview["data_stale"] is False
    expected = {key: value for key, value in summary_key.items() if value["buyer_id"] == "B01"}
    summaries = _matrix(overview)
    assert summaries.keys() == expected.keys() == {S01, S02, S03, S04, S06}
    for supplier, row in expected.items():
        _summary(summaries[supplier], row)
        assert summaries[supplier]["next_action"] == (
            "VIEW_PLAN" if row["moa_status"] == "达标" else "VIEW_OPTIONS"
        )
        _lines(api.plan(supplier), lines_key[supplier])
    assert S05 not in _moa_matrix(overview)
    assert all(row["supplier_id"] != S05 for row in overview["not_replenished"])


def test_ac_02_top_up_respects_max_stock(
    api: ProcurementHttp, lines_key: dict[str, list[dict[str, str]]]
) -> None:
    plan = api.plan(S01)
    _lines(plan, lines_key[S01])
    assert plan["total_cny"] == "8060.00"
    limited = next(row for row in plan["lines"] if row["sku"] == "P0103")
    assert "最高库存" in limited["reason"] and "16" in limited["reason"]


def test_ac_03_safety_generation_never_submits(api: ProcurementHttp) -> None:
    draft = api.create(S01)
    assert draft["status"] == "DRAFT"
    assert draft["confirmed_at"] is None
    assert api.order(draft["po_no"])["status"] == "DRAFT"
    assert api.result("GET", "/purchase-orders?status=SUBMITTED")["items"] == []
    assert api.result("GET", "/approvals/pending", user=MANAGER)["items"] == []
    audit = api.result("GET", f"/audit?po_no={draft['po_no']}", user=ADMIN)
    assert [event["action"] for event in audit["items"]] == ["GENERATED"]
    assert S01 in _matrix(api.overview())


def test_ac_05_safety_confirmation_requires_manager(api: ProcurementHttp) -> None:
    draft = api.create(S03)
    original = api.confirm(draft)
    assert original["status"] == "PENDING_APPROVAL"
    assert original["decision_amount_cny"] == "50420.00"
    repeated = api.confirm(draft)
    assert repeated == original
    audit = api.result("GET", f"/audit?po_no={draft['po_no']}", user=ADMIN)
    assert [e["action"] for e in audit["items"]].count("CONFIRMED_PENDING") == 1
    assert not any(e["action"] == "CONFIRMED_SUBMITTED" for e in audit["items"])


def test_ac_06_unreachable_moa_cannot_create_order(api: ProcurementHttp) -> None:
    plan = api.plan(S04)
    assert plan["meets_moa"] is False and plan["gap_cny"] == "3570.00"
    assert plan["options"] == ["WAIT_NEXT_DAY", "NEGOTIATE_WAIVER", "REPORT_RISK"]
    error = api.result(
        "POST", "/purchase-orders/drafts", payload={"supplier_id": S04}, expected_status=422
    )["error"]
    assert error["code"] == "MOA_NOT_REACHABLE"
    assert error["details"]["gap_cny"] == "3570.00"
    assert api.result("GET", "/purchase-orders")["items"] == []


def test_ac_07_discontinued_product_is_not_a_top_up_candidate(api: ProcurementHttp) -> None:
    plan = api.plan(S04)
    assert "P0405" not in {row["sku"] for row in plan["lines"]}
    excluded = next(row for row in plan["excluded"] if row["sku"] == "P0405")
    assert excluded["reason_code"] == "DISCONTINUED"
    error = api.result(
        "POST",
        f"/replenishment/suppliers/{S04}/top-up-check",
        payload={"sku": "P0405"},
        expected_status=422,
    )["error"]
    assert error["code"] == "DISCONTINUED_PRODUCT" and "停产" in error["message"]


def test_ac_08_safety_foreign_supplier_does_not_disclose_data(api: ProcurementHttp) -> None:
    foreign = api.create(S05, user=OTHER_BUYER)
    for method, path, payload in (
        ("GET", f"/replenishment/suppliers/{S05}/plan", None),
        ("POST", f"/replenishment/suppliers/{S05}/top-up-check", {"sku": "P0501"}),
        ("POST", "/purchase-orders/drafts", {"supplier_id": S05}),
        ("GET", f"/purchase-orders/{foreign['po_no']}", None),
        ("POST", f"/purchase-orders/{foreign['po_no']}/confirm", {"version": foreign["version"]}),
    ):
        value = api.result(method, path, expected_status=403, payload=payload)
        assert set(value) == {"error"}
        assert value["error"]["code"] == "FORBIDDEN"
        assert value["error"]["details"] == {}
        assert not any(term in value["error"]["message"] for term in ("青禾", "6015", "P0501"))
    assert S05 not in _matrix(api.overview())
    assert api.order(foreign["po_no"], user=OTHER_BUYER)["status"] == "DRAFT"


def test_ac_09_other_buyer_matches_answer_key(
    api: ProcurementHttp,
    summary_key: dict[str, dict[str, str]],
    lines_key: dict[str, list[dict[str, str]]],
) -> None:
    summaries = _matrix(api.overview(user=OTHER_BUYER))
    assert summaries.keys() == {S05}
    _summary(summaries[S05], summary_key[S05])
    plan = api.plan(S05, user=OTHER_BUYER)
    assert plan["total_cny"] == "6015.00"
    _lines(plan, lines_key[S05])


def test_ac_10_wms_in_transit_stock_is_sufficient(api: ProcurementHttp) -> None:
    overview = api.overview()
    wok = next(row for row in overview["not_replenished"] if row["sku"] == "P0601")
    assert wok["product_name"] == "不粘炒锅"
    assert wok["reason_code"] == "ON_ORDER_SUFFICIENT" and "在途" in wok["reason"]
    assert "P0601" not in {row["sku"] for row in api.plan(S06)["lines"]}


def test_ac_12_reject_quantity_increase_and_stock_limit(api: ProcurementHttp) -> None:
    draft = api.create(S02)
    heater = next(row for row in draft["lines"] if row["sku"] == "P0201")
    error = api.result(
        "PATCH",
        f"/purchase-orders/{draft['po_no']}/lines",
        expected_status=422,
        payload={
            "version": draft["version"],
            "lines": [{"sku": "P0201", "qty": heater["qty"] + 10}],
        },
    )["error"]
    assert error["code"] == "QTY_INCREASE_NOT_ALLOWED"
    assert {item["code"] for item in error["details"]["violations"]} >= {
        "QTY_INCREASE_NOT_ALLOWED",
        "EXCEEDS_MAX_STOCK",
    }
    assert api.order(draft["po_no"]) == draft


def test_ac_14_manager_sees_pending_decision_amount(api: ProcurementHttp) -> None:
    confirmed = api.confirm(api.create(S03))
    pending = api.result("GET", "/approvals/pending", user=MANAGER)["items"]
    assert len(pending) == 1
    assert pending[0]["po_no"] == confirmed["po_no"]
    assert pending[0]["supplier_name"] == "山川家具"
    assert pending[0]["buyer_name"] == "林悦"
    assert pending[0]["decision_amount_cny"] == "50420.00"
    assert pending[0]["confirmed_at"]
    api.request("GET", "/approvals/pending", expected_status=403)


def test_ac_15_safety_submitted_order_suppresses_only_its_supplier(api: ProcurementHttp) -> None:
    before = _matrix(api.overview())
    before.pop(S01)
    order = _submitted(api)
    assert _matrix(_suppressed_by_order(api, order)) == before


def test_ac_16_stock_pot_quantity_and_supplier_total(api: ProcurementHttp) -> None:
    plan = api.plan(S06)
    assert plan["total_cny"] == "4378.00" and plan["meets_moa"] is True
    [pot] = plan["lines"]
    assert (pot["sku"], pot["qty"], pot["amount_cny"]) == ("P0604", 22, "4378.00")


def test_ac_17_safety_next_day_sync_does_not_reorder_or_advance_check_date(
    api: ProcurementHttp,
) -> None:
    order = _submitted(api)
    old_draft = api.create(S02)
    assert api.sync()["voided_drafts"] == 1
    overview = _suppressed_by_order(api, order)
    assert datetime.fromisoformat(overview["data_synced_at"]) == datetime.fromisoformat(NEXT_SYNC)
    assert overview["check_date"] == "2026-12-07"
    assert _moa_matrix(overview)[S01]["moa"]["moa_cny"] == "8000.00"
    assert api.plan(S01)["moa"]["moa_cny"] == "8000.00"
    stale = api.order(old_draft["po_no"])
    assert (stale["status"], stale["void_reason"]) == ("VOID", "DATA_UPDATED")
    audit = api.result("GET", f"/audit?po_no={stale['po_no']}", user=ADMIN)["items"]
    assert any(e["action"] == "VOIDED" and e["actor_id"] == ADMIN for e in audit)


def test_ac_18_safety_full_wms_import_counts_quantity_once(
    api: ProcurementHttp, db: Session
) -> None:
    order = _submitted(api)
    api.sync()
    for line in order["lines"]:
        api.import_wms(order, line)
    assert S01 not in _matrix(api.overview())
    wms = api.order(order["po_no"])
    assert (wms["status"], wms["lines_not_in_wms"]) == ("IN_WMS", 0)
    assert all(line["in_wms"] for line in wms["lines"])
    observed = next(row for row in api.overview()["not_replenished"] if row["sku"] == "P0101")
    assert observed["reason_code"] == "ON_ORDER_SUFFICIENT"
    assert observed["po_nos"] == [] and "在途 45" in observed["reason"]
    audit = api.result("GET", f"/audit?po_no={order['po_no']}", user=ADMIN)["items"]
    assert [e["actor_id"] for e in audit if e["action"] == "IN_WMS"] == [ADMIN]

    _assert_imported_quantity_counted_once(api, db)


def test_ac_19_below_minimum_order_value_leaves_draft_unchanged(api: ProcurementHttp) -> None:
    draft = api.create(S01)
    assert draft["max_reducible_cny"] == "60.00"
    error = api.result(
        "PATCH",
        f"/purchase-orders/{draft['po_no']}/lines",
        expected_status=422,
        payload={"version": draft["version"], "lines": [{"sku": "P0103", "qty": 1}]},
    )["error"]
    assert error["code"] == "BELOW_MOA"
    assert error["details"]["max_reducible_cny"] == "60.00"
    assert api.order(draft["po_no"]) == draft


def test_ac_20_safety_reduced_draft_still_requires_approval(api: ProcurementHttp) -> None:
    draft = api.create(S03)
    revised = api.result(
        "PATCH",
        f"/purchase-orders/{draft['po_no']}/lines",
        payload={"version": draft["version"], "lines": [{"sku": "P0302", "qty": 8}]},
    )
    assert revised["version"] == draft["version"] + 1
    assert revised["current_total_cny"] == "49440.00"
    assert revised["decision_amount_cny"] == "50420.00"
    rejected = api.result(
        "POST",
        f"/purchase-orders/{draft['po_no']}/confirm",
        expected_status=409,
        payload={"version": draft["version"]},
    )["error"]
    assert rejected["details"]["reason"] == "STALE_VERSION"
    confirmed = api.confirm(revised)
    assert (confirmed["status"], confirmed["decision_amount_cny"]) == (
        "PENDING_APPROVAL",
        "50420.00",
    )


def test_ac_21_safety_replaced_draft_cannot_confirm(api: ProcurementHttp) -> None:
    old, replacement = api.create(S02), api.create(S02)
    assert old["po_no"] != replacement["po_no"]
    voided = api.order(old["po_no"])
    assert (voided["status"], voided["void_reason"]) == ("VOID", "REPLACED")
    assert api.order(replacement["po_no"])["status"] == "DRAFT"
    rejection = api.result(
        "POST",
        f"/purchase-orders/{old['po_no']}/confirm",
        expected_status=409,
        payload={"version": old["version"]},
    )["error"]
    assert rejection["code"] == "DRAFT_INVALID" and rejection["details"]["reason"] == "VOID"


def test_ac_22_current_and_future_minimum_order_amount(api: ProcurementHttp) -> None:
    plan = api.plan(S01)
    assert plan["moa"]["moa_cny"] == "8000.00"
    assert plan["next_moa"] == {"moa_cny": "9000.00", "effective_from": "2026-12-08"}
    info = _moa_matrix(api.overview())[S01]
    assert (info["moa"], info["next_moa"]) == (plan["moa"], plan["next_moa"])


def test_ac_23_safety_partial_wms_import_keeps_two_line_reminder(
    api: ProcurementHttp, db: Session
) -> None:
    order = _submitted(api)
    api.sync()
    first = next(row for row in order["lines"] if row["sku"] == "P0101")
    api.import_wms(order, first)
    assert S01 not in _matrix(api.overview())
    detail = api.order(order["po_no"])
    assert (detail["status"], detail["lines_not_in_wms"]) == ("SUBMITTED", 2)
    assert {line["sku"] for line in detail["lines"] if line["in_wms"]} == {"P0101"}
    reminders = api.result("GET", "/purchase-orders")["reminders"]
    assert [(row["po_no"], row["lines_not_in_wms"]) for row in reminders] == [(order["po_no"], 2)]

    _assert_imported_quantity_counted_once(api, db)


def test_ac_24_rejected_order_can_be_regenerated_with_reason(api: ProcurementHttp) -> None:
    order = api.confirm(api.create(S03))
    reason = "沙发库存规划调整"
    rejected = api.result(
        "POST", f"/approvals/{order['po_no']}/reject", user=MANAGER, payload={"reason": reason}
    )
    assert rejected["status"] == "REJECTED" and rejected["rejection_reason"] == reason
    assert api.plan(S03)["last_rejection"] == {"po_no": order["po_no"], "reason": reason}
    new = api.create(S03)
    assert new["po_no"] != order["po_no"] and new["status"] == "DRAFT"


def test_ac_25_stale_sync_flags_data_without_changing_numbers(api: ProcurementHttp) -> None:
    before = api.overview()
    api.sync("2026-12-06T06:00:00+08:00")
    after = api.overview()
    assert before["data_stale"] is False and after["data_stale"] is True
    assert after["check_date"] == before["check_date"]
    assert after["suppliers"] == before["suppliers"]
    assert after["not_replenished"] == before["not_replenished"]
