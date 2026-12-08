"""补货方案测试：对照 `test-data/answer_key/` 标准答案，以及不补货原因和确定性。"""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from app.engine import compute
from app.engine.types import (
    LINE_REPLENISH,
    LINE_TOP_UP,
    OPTIONS_BELOW_MOA,
    REASON_DISCONTINUED,
    REASON_ON_ORDER_SUFFICIENT,
    REASON_SYSTEM_PO_IN_TRANSIT,
    EngineOutput,
    MoaInput,
    SupplierPlan,
)

from .fixtures import ANSWER_KEY_DIR, load_engine_input, read_csv, with_system_on_order

LINE_TYPES = {"触发": LINE_REPLENISH, "凑单": LINE_TOP_UP}


@pytest.fixture
def output() -> EngineOutput:
    return compute(load_engine_input())


def _plans(output: EngineOutput) -> dict[str, SupplierPlan]:
    return {plan.supplier_id: plan for plan in output.suppliers}


def test_summary_matches_answer_key(output: EngineOutput) -> None:
    # FR4.2、FR14.3、AC-01、AC-09、AC-16：6 家供应商合计、差额、是否达标
    expected = read_csv(ANSWER_KEY_DIR / "expected_po_summary.csv")
    plans = _plans(output)
    assert sorted(plans) == sorted(row["supplier_id"] for row in expected)
    for row in expected:
        plan = plans[row["supplier_id"]]
        assert plan.supplier_name == row["supplier_name"]
        assert plan.moa.moa_cny == Decimal(row["moa_cny"])
        assert plan.triggered_total_cny == Decimal(row["triggered_total_cny"])
        assert plan.total_cny == Decimal(row["po_total_cny"])
        assert plan.gap_cny == Decimal(row["gap_cny"])
        assert plan.meets_moa is (row["moa_status"] == "达标")
    assert [p.supplier_id for p in output.suppliers if p.needs_approval] == ["S03"]


def test_lines_match_answer_key(output: EngineOutput) -> None:
    # FR4.1、FR4.2、AC-02：14 行逐行一致（顺序、类型、数量、单价、金额、覆盖率）
    expected = read_csv(ANSWER_KEY_DIR / "expected_po_lines.csv")
    actual = [
        (plan.supplier_id, line) for plan in output.suppliers for line in plan.lines
    ]
    assert len(actual) == len(expected) == 14
    for (supplier_id, line), row in zip(actual, expected, strict=True):
        assert supplier_id == row["supplier_id"]
        assert (line.sku, line.product_name) == (row["sku"], row["product_name"])
        assert line.line_type == LINE_TYPES[row["line_type"]]
        assert line.qty == int(row["qty"])
        assert line.unit_cost_cny == Decimal(row["unit_cost_cny"])
        assert line.amount_cny == Decimal(row["amount_cny"])
        assert line.cover_ratio == Decimal(row["cover_ratio"])
        assert line.reason


def test_beian_reasons_and_next_moa(output: EngineOutput) -> None:
    # AC-02：遮光窗帘 2.0m 受最高库存限制
    # AC-22：起订额 8,000，下一条 2026-12-08 起 9,000
    plan = _plans(output)["S01"]
    reasons = {line.sku: line.reason for line in plan.lines}
    assert "受最高库存限制只能加 16 件" in reasons["P0103"]
    assert "覆盖率最低" in reasons["P0103"]
    assert "低于最低库存" in reasons["P0101"]
    assert plan.moa.effective_from == date(2026, 1, 1)
    assert plan.next_moa == MoaInput(Decimal("9000"), date(2026, 12, 8))


def test_top_up_overshoot_is_below_last_unit_cost(output: EngineOutput) -> None:
    # R-07：允许略超起订额，超出的金额小于最后加入商品的单价；不超过补货空间
    for plan in output.suppliers:
        for line in plan.lines:
            assert line.qty <= line.room_qty
        top_ups = [line for line in plan.lines if line.line_type == LINE_TOP_UP]
        if plan.meets_moa and top_ups:
            assert plan.total_cny - plan.moa.moa_cny < top_ups[-1].unit_cost_cny


def test_mingguang_below_moa_offers_three_options(output: EngineOutput) -> None:
    # R-08、FR2.8、AC-06：差 3,570，不出方案，给三个选项
    # R-09、AC-07：水晶吊灯只在 excluded
    plan = _plans(output)["S04"]
    assert not plan.meets_moa
    assert plan.gap_cny == Decimal("3570")
    assert plan.options == list(OPTIONS_BELOW_MOA)
    assert [(e.sku, e.reason_code) for e in plan.excluded] == [
        ("P0405", REASON_DISCONTINUED)
    ]
    assert "P0405" not in {line.sku for line in plan.lines}
    assert "P0405" not in {item.sku for item in output.not_replenished}
    assert all(p.options == [] for p in output.suppliers if p.meets_moa)


def test_not_replenished_on_order_sufficient(output: EngineOutput) -> None:
    # FR3.3、AC-10：不粘炒锅 8 + 20 > 10，在途足够
    reasons = {item.sku: item for item in output.not_replenished}
    assert reasons["P0601"].reason_code == REASON_ON_ORDER_SUFFICIENT
    assert reasons["P0601"].po_nos == []
    assert "在途足够" in reasons["P0601"].reason
    assert {item.reason_code for item in output.not_replenished} == {
        REASON_ON_ORDER_SUFFICIENT
    }


def test_system_po_in_transit_removes_supplier_plan() -> None:
    # R-14、FR3.3、AC-15：北岸布艺的单已提交（WMS 未录入），不再建议补货并说明单号
    po_no = "QM-20261207-0001"
    engine_input = with_system_on_order(
        load_engine_input(), "S01", po_no, {"P0101": 45, "P0103": 16, "P0102": 4}
    )
    output = compute(engine_input)
    assert "S01" not in _plans(output)
    item = next(i for i in output.not_replenished if i.sku == "P0101")
    assert item.reason_code == REASON_SYSTEM_PO_IN_TRANSIT
    assert item.po_nos == [po_no]
    assert item.reason == f"已有采购单 {po_no} 在途"
    # 其他 5 家结论不变
    baseline = _plans(compute(load_engine_input()))
    for supplier_id, plan in _plans(output).items():
        assert plan == baseline[supplier_id]
    # 起订额仍可查到
    info = next(i for i in output.moas_applied if i.supplier_id == "S01")
    assert info.moa is not None and info.moa.moa_cny == Decimal("8000")


def test_moas_applied_covers_every_supplier(output: EngineOutput) -> None:
    # 契约第 6 节：moas_applied 列出每家供应商（含当天不补货的）
    assert [i.supplier_id for i in output.moas_applied] == [
        "S01",
        "S02",
        "S03",
        "S04",
        "S05",
        "S06",
    ]
    assert not output.data_stale


def test_same_input_gives_same_output() -> None:
    # FR2.11、NFR2：同样输入两次结果完全相同
    engine_input = load_engine_input()
    assert compute(engine_input) == compute(engine_input)


def test_missing_current_moa_does_not_prevent_other_supplier_plans() -> None:
    source = load_engine_input()
    future = MoaInput(Decimal("9000"), date(2026, 12, 8))
    without_current = [
        replace(supplier, moas=[future]) if supplier.supplier_id == "S01" else supplier
        for supplier in source.suppliers
    ]
    baseline = _plans(compute(source))
    assert "S01" in baseline
    output = compute(replace(source, suppliers=without_current))
    assert _plans(output) == {key: value for key, value in baseline.items() if key != "S01"}
    info = next(info for info in output.moas_applied if info.supplier_id == "S01")
    assert info.moa is None and info.next_moa == future
