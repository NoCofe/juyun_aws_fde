"""基础规则函数测试（R-01、R-02、R-04、R-06、R-09、R-14、R-15）。"""

from datetime import date, datetime
from decimal import Decimal

import pytest

from app.engine import rules
from app.engine.types import STATUS_DISCONTINUED, MoaInput, SystemOnOrder

from .fixtures import make_product


def test_needs_replenishment_when_stock_at_or_below_min() -> None:
    # R-01：P0202 13片油汀 现有 10 = 最低 10，也要补
    assert rules.needs_replenishment(make_product(min_qty=10, on_hand_qty=10))
    assert rules.needs_replenishment(make_product(min_qty=20, on_hand_qty=15))
    assert not rules.needs_replenishment(make_product(min_qty=10, on_hand_qty=11))
    # 在途补得上就不补：P0601 现有 8 + 在途 20 > 10
    assert not rules.needs_replenishment(
        make_product(on_hand_qty=8, wms_on_order_qty=20)
    )
    # R-09：停产不补
    assert not rules.needs_replenishment(
        make_product(status=STATUS_DISCONTINUED, on_hand_qty=1)
    )


def test_replenish_qty_is_max_minus_stock_and_on_order() -> None:
    # R-02：P0604 珐琅汤锅 30 − 3 − 5 = 22
    product = make_product(min_qty=12, max_qty=30, on_hand_qty=3, wms_on_order_qty=5)
    assert rules.replenish_qty(product) == 22
    assert rules.room_qty(make_product(max_qty=30, on_hand_qty=35)) == 0


def test_total_on_order_merges_wms_and_system_orders() -> None:
    # R-14：在途 = WMS 在途 + 本系统未进 WMS 的行
    product = make_product(
        wms_on_order_qty=5,
        system_on_order=[
            SystemOnOrder("QM-20261207-0001", 3),
            SystemOnOrder("QM-20261207-0002", 2),
        ],
    )
    assert rules.system_on_order_qty(product) == 5
    assert rules.total_on_order(product) == 10


def test_cover_ratio_rounds_half_up_to_four_places() -> None:
    # R-06：P0102 22 ÷ 15 = 1.46666… → 1.4667；P0404 70 ÷ 30 → 2.3333
    assert rules.cover_ratio(make_product(min_qty=15, on_hand_qty=22)) == Decimal(
        "1.4667"
    )
    assert rules.cover_ratio(
        make_product(min_qty=30, max_qty=80, on_hand_qty=70)
    ) == Decimal("2.3333")
    # 0.00005 进位：1 ÷ 20000 = 0.00005 → 0.0001
    assert rules.cover_ratio(
        make_product(min_qty=20000, max_qty=20000, on_hand_qty=1)
    ) == Decimal("0.0001")


def test_select_moa_uses_latest_effective_and_reports_next() -> None:
    # R-04、FR3.4：北岸布艺 检查日 2026-12-07 取 8,000；2026-12-08 起 9,000
    moas = [
        MoaInput(Decimal("8000"), date(2026, 1, 1)),
        MoaInput(Decimal("9000"), date(2026, 12, 8)),
    ]
    current = rules.select_moa(moas, date(2026, 12, 7))
    upcoming = rules.select_next_moa(moas, date(2026, 12, 7))
    assert current == MoaInput(Decimal("8000"), date(2026, 1, 1))
    assert upcoming == MoaInput(Decimal("9000"), date(2026, 12, 8))
    assert rules.select_moa(moas, date(2026, 12, 8)) == upcoming
    assert rules.select_next_moa(moas, date(2026, 12, 8)) is None
    assert rules.select_moa(moas, date(2025, 12, 31)) is None
    with pytest.raises(ValueError, match="同一生效日期"):
        rules.select_moa(
            [*moas, MoaInput(Decimal("7000"), date(2026, 1, 1))], date(2026, 12, 7)
        )


def test_is_data_stale_before_six_on_check_date() -> None:
    # R-15：早于检查日 06:00（+08:00）提示数据可能过期
    check_date = date(2026, 12, 7)
    assert not rules.is_data_stale(
        datetime.fromisoformat("2026-12-07T06:00:00+08:00"), check_date
    )
    assert rules.is_data_stale(
        datetime.fromisoformat("2026-12-06T06:00:00+08:00"), check_date
    )
    assert rules.is_data_stale(
        datetime.fromisoformat("2026-12-06T21:59:59+00:00"), check_date
    )
    with pytest.raises(ValueError, match="时区"):
        rules.is_data_stale(datetime(2026, 12, 7, 6, 0), check_date)


def test_product_input_rejects_invalid_values() -> None:
    with pytest.raises(ValueError, match="状态"):
        make_product(status="UNKNOWN")
    with pytest.raises(ValueError, match="最低库存"):
        make_product(min_qty=40, max_qty=30)
    with pytest.raises(TypeError, match="Decimal"):
        make_product(unit_cost_cny=1.5)
