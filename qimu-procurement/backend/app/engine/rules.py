"""补货规则的基础函数（R-01、R-02、R-04、R-06、R-09、R-14、R-15）。

每个函数都是纯函数，只依赖参数。
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from app.engine.types import STATUS_ACTIVE, MoaInput, ProductInput

COVER_RATIO_PLACES = Decimal("0.0001")
BUSINESS_TZ = timezone(timedelta(hours=8))
DAILY_SYNC_TIME = time(6, 0)


def system_on_order_qty(product: ProductInput) -> int:
    """本系统在途数量：已提交、待审批、已批准且未进 WMS 的行合计（R-14）。"""
    return sum(item.qty for item in product.system_on_order)


def total_on_order(product: ProductInput) -> int:
    """在途合计 = WMS 在途 + 本系统在途（R-14）。"""
    return product.wms_on_order_qty + system_on_order_qty(product)


def is_active(product: ProductInput) -> bool:
    return product.status == STATUS_ACTIVE


def needs_replenishment(product: ProductInput) -> bool:
    """在售且 现有 + 在途 ≤ 最低库存 时需要补货（R-01）；停产商品不补（R-09）。"""
    if not is_active(product):
        return False
    return product.on_hand_qty + total_on_order(product) <= product.min_qty


def room_qty(product: ProductInput) -> int:
    """补货空间 = 最高库存 − 现有 − 在途，不小于 0（R-05、R-07）。"""
    return max(product.max_qty - product.on_hand_qty - total_on_order(product), 0)


def replenish_qty(product: ProductInput) -> int:
    """补货量 = 最高库存 − 现有 − 在途（R-02）。"""
    return room_qty(product)


def cover_ratio(product: ProductInput) -> Decimal:
    """覆盖率 = (现有 + 在途) ÷ 最低库存，四舍五入保留 4 位小数（R-06）。"""
    stock = Decimal(product.on_hand_qty + total_on_order(product))
    return (stock / Decimal(product.min_qty)).quantize(
        COVER_RATIO_PLACES, rounding=ROUND_HALF_UP
    )


def _ensure_unique_dates(moas: list[MoaInput]) -> None:
    dates = [moa.effective_from for moa in moas]
    duplicates = sorted({d for d in dates if dates.count(d) > 1})
    if duplicates:
        raise ValueError(
            f"同一供应商同一生效日期有多条起订额：{duplicates[0].isoformat()}"
        )


def select_moa(moas: list[MoaInput], check_date: date) -> MoaInput | None:
    """取生效日期不晚于检查日的最新一条起订额（R-04）；没有时返回 None。"""
    _ensure_unique_dates(moas)
    effective = [moa for moa in moas if moa.effective_from <= check_date]
    return max(effective, key=lambda moa: moa.effective_from, default=None)


def select_next_moa(moas: list[MoaInput], check_date: date) -> MoaInput | None:
    """取生效日期在检查日之后最早的一条起订额（FR3.4）；没有时返回 None。"""
    _ensure_unique_dates(moas)
    upcoming = [moa for moa in moas if moa.effective_from > check_date]
    return min(upcoming, key=lambda moa: moa.effective_from, default=None)


def is_data_stale(data_synced_at: datetime, check_date: date) -> bool:
    """数据同步时间早于检查日当天 06:00（+08:00）时提示数据可能过期（R-15）。"""
    if data_synced_at.tzinfo is None:
        raise ValueError("数据同步时间必须带时区")
    cutoff = datetime.combine(check_date, DAILY_SYNC_TIME, tzinfo=BUSINESS_TZ)
    return data_synced_at < cutoff
