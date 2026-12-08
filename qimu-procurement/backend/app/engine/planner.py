"""补货与凑单方案（R-03、R-05 到 R-09、FR3.3）和入口 `compute()`。"""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from app.engine import rules
from app.engine.types import (
    APPROVAL_THRESHOLD_CNY,
    LINE_REPLENISH,
    LINE_TOP_UP,
    OPTIONS_BELOW_MOA,
    REASON_DISCONTINUED,
    REASON_ON_ORDER_SUFFICIENT,
    REASON_SYSTEM_PO_IN_TRANSIT,
    EngineInput,
    EngineOutput,
    ExcludedProduct,
    MoaApplied,
    NotReplenished,
    PlanLine,
    ProductInput,
    SupplierInput,
    SupplierMoaInfo,
    SupplierPlan,
)

MONEY_PLACES = Decimal("0.01")
ZERO = Decimal("0.00")


def _money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_PLACES, rounding=ROUND_HALF_UP)


def _amount(qty: int, unit_cost: Decimal) -> Decimal:
    return _money(unit_cost * qty)


def _replenish_line(product: ProductInput) -> PlanLine:
    on_order = rules.total_on_order(product)
    qty = rules.replenish_qty(product)
    stock = product.on_hand_qty + on_order
    relation = "等于" if stock == product.min_qty else "低于"
    reason = (
        f"现有 {product.on_hand_qty} + 在途 {on_order} = {stock}，"
        f"{relation}最低库存 {product.min_qty}，补到最高库存 {product.max_qty}"
    )
    return PlanLine(
        sku=product.sku,
        product_name=product.product_name,
        line_type=LINE_REPLENISH,
        qty=qty,
        unit_cost_cny=product.unit_cost_cny,
        amount_cny=_amount(qty, product.unit_cost_cny),
        cover_ratio=rules.cover_ratio(product),
        room_qty=qty,
        reason=reason,
    )


def _is_top_up_candidate(product: ProductInput) -> bool:
    """凑单候选：在售、当天不补、补货空间 > 0、近 28 天卖出过（R-05、R-09）。"""
    return (
        rules.is_active(product)
        and not rules.needs_replenishment(product)
        and rules.room_qty(product) > 0
        and product.qty_sold_28d > 0
    )


def _sorted_candidates(products: list[ProductInput]) -> list[ProductInput]:
    """覆盖率升序、近 28 天销量降序、商品编码升序（R-06）。"""
    candidates = [p for p in products if _is_top_up_candidate(p)]
    return sorted(
        candidates, key=lambda p: (rules.cover_ratio(p), -p.qty_sold_28d, p.sku)
    )


def _top_up_reason(rank: int, ratio: Decimal, qty: int, limited_by_room: bool) -> str:
    position = "覆盖率最低" if rank == 1 else f"覆盖率第 {rank} 低"
    base = f"凑单：{position}（{ratio}）"
    if limited_by_room:
        return f"{base}，受最高库存限制只能加 {qty} 件"
    return f"{base}，加 {qty} 件补足起订额差额"


def _top_up_lines(products: list[ProductInput], gap: Decimal) -> list[PlanLine]:
    """逐个加「补货空间」与「补足差额所需件数（向上取整）」中较小者，凑够即停（R-07）。"""
    lines: list[PlanLine] = []
    for rank, product in enumerate(_sorted_candidates(products), start=1):
        if gap <= 0:
            break
        room = rules.room_qty(product)
        needed = int(
            (gap / product.unit_cost_cny).to_integral_value(rounding=ROUND_CEILING)
        )
        qty = min(room, needed)
        amount = _amount(qty, product.unit_cost_cny)
        ratio = rules.cover_ratio(product)
        lines.append(
            PlanLine(
                sku=product.sku,
                product_name=product.product_name,
                line_type=LINE_TOP_UP,
                qty=qty,
                unit_cost_cny=product.unit_cost_cny,
                amount_cny=amount,
                cover_ratio=ratio,
                room_qty=room,
                reason=_top_up_reason(rank, ratio, qty, room < needed),
            )
        )
        gap -= amount
    return lines


def _excluded(products: list[ProductInput]) -> list[ExcludedProduct]:
    """停产商品只进 excluded，不补货也不凑单（R-09）。"""
    return [
        ExcludedProduct(
            sku=p.sku, product_name=p.product_name, reason_code=REASON_DISCONTINUED
        )
        for p in sorted(products, key=lambda p: p.sku)
        if not rules.is_active(p)
    ]


def _sum_amounts(lines: list[PlanLine]) -> Decimal:
    return _money(sum((line.amount_cny for line in lines), ZERO))


def _plan_supplier(
    supplier: SupplierInput, info: SupplierMoaInfo
) -> SupplierPlan | None:
    """一家供应商一个方案；当天没有商品需要补货时返回 None（R-03）。"""
    triggered = sorted(
        (p for p in supplier.products if rules.needs_replenishment(p)),
        key=lambda p: p.sku,
    )
    if not triggered:
        return None
    if info.moa is None:
        raise ValueError(f"供应商 {supplier.supplier_id} 在检查日没有生效的起订额")
    replenish = [_replenish_line(p) for p in triggered]
    triggered_total = _sum_amounts(replenish)
    top_up = _top_up_lines(supplier.products, info.moa.moa_cny - triggered_total)
    lines = replenish + top_up
    total = _sum_amounts(lines)
    meets_moa = total >= info.moa.moa_cny
    return SupplierPlan(
        supplier_id=supplier.supplier_id,
        supplier_name=supplier.supplier_name,
        moa=info.moa,
        next_moa=info.next_moa,
        lines=lines,
        triggered_total_cny=triggered_total,
        total_cny=total,
        meets_moa=meets_moa,
        gap_cny=ZERO if meets_moa else _money(info.moa.moa_cny - total),
        needs_approval=total > APPROVAL_THRESHOLD_CNY,
        options=[] if meets_moa else list(OPTIONS_BELOW_MOA),
        excluded=_excluded(supplier.products),
    )


def _po_nos(product: ProductInput) -> list[str]:
    return sorted({item.po_no for item in product.system_on_order if item.qty > 0})


def _not_replenished(supplier_id: str, product: ProductInput) -> NotReplenished | None:
    """在途足够或已有本系统采购单在途的在售商品（契约第 6 节判断条件）。"""
    if not rules.is_active(product) or product.on_hand_qty > product.min_qty:
        return None
    with_wms = product.on_hand_qty + product.wms_on_order_qty
    if with_wms > product.min_qty:
        code, po_nos = REASON_ON_ORDER_SUFFICIENT, []
        reason = (
            f"在途足够：现有 {product.on_hand_qty} + 在途 {product.wms_on_order_qty} = "
            f"{with_wms}，高于最低库存 {product.min_qty}"
        )
    elif with_wms + rules.system_on_order_qty(product) > product.min_qty:
        code, po_nos = REASON_SYSTEM_PO_IN_TRANSIT, _po_nos(product)
        reason = f"已有采购单 {'、'.join(po_nos)} 在途"
    else:
        return None
    return NotReplenished(
        supplier_id=supplier_id,
        sku=product.sku,
        product_name=product.product_name,
        reason_code=code,
        po_nos=po_nos,
        reason=reason,
    )


def _moa_info(supplier: SupplierInput, engine_input: EngineInput) -> SupplierMoaInfo:
    current = rules.select_moa(supplier.moas, engine_input.check_date)
    return SupplierMoaInfo(
        supplier_id=supplier.supplier_id,
        supplier_name=supplier.supplier_name,
        moa=MoaApplied(current.moa_cny, current.effective_from) if current else None,
        next_moa=rules.select_next_moa(supplier.moas, engine_input.check_date),
    )


def compute(engine_input: EngineInput) -> EngineOutput:
    """计算当天的补货与凑单方案；同样输入输出完全相同（FR2.11）。"""
    suppliers = sorted(engine_input.suppliers, key=lambda s: s.supplier_id)
    moas_applied = [_moa_info(s, engine_input) for s in suppliers]
    plans: list[SupplierPlan] = []
    not_replenished: list[NotReplenished] = []
    for supplier, info in zip(suppliers, moas_applied, strict=True):
        plan = _plan_supplier(supplier, info)
        if plan is not None:
            plans.append(plan)
        for product in sorted(supplier.products, key=lambda p: p.sku):
            item = _not_replenished(supplier.supplier_id, product)
            if item is not None:
                not_replenished.append(item)
    return EngineOutput(
        check_date=engine_input.check_date,
        data_synced_at=engine_input.data_synced_at,
        data_stale=rules.is_data_stale(
            engine_input.data_synced_at, engine_input.check_date
        ),
        suppliers=plans,
        not_replenished=not_replenished,
        moas_applied=moas_applied,
    )
