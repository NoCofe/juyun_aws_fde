"""契约 C1 的数据结构：补货计算的输入和输出。

只用标准库。金额和覆盖率一律用 `Decimal`，不用浮点数（NFR2）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

STATUS_ACTIVE = "ACTIVE"
STATUS_DISCONTINUED = "DISCONTINUED"
PRODUCT_STATUSES = (STATUS_ACTIVE, STATUS_DISCONTINUED)

LINE_REPLENISH = "REPLENISH"
LINE_TOP_UP = "TOP_UP"

REASON_ON_ORDER_SUFFICIENT = "ON_ORDER_SUFFICIENT"
REASON_SYSTEM_PO_IN_TRANSIT = "SYSTEM_PO_IN_TRANSIT"
REASON_DISCONTINUED = "DISCONTINUED"

OPTION_WAIT_NEXT_DAY = "WAIT_NEXT_DAY"
OPTION_NEGOTIATE_WAIVER = "NEGOTIATE_WAIVER"
OPTION_REPORT_RISK = "REPORT_RISK"
OPTIONS_BELOW_MOA = (OPTION_WAIT_NEXT_DAY, OPTION_NEGOTIATE_WAIVER, OPTION_REPORT_RISK)

APPROVAL_THRESHOLD_CNY = Decimal("50000")


# ---------- 输入 ----------


@dataclass(frozen=True)
class MoaInput:
    moa_cny: Decimal
    effective_from: date

    def __post_init__(self) -> None:
        if not isinstance(self.moa_cny, Decimal):
            raise TypeError(
                f"起订额必须是 Decimal，实际是 {type(self.moa_cny).__name__}"
            )
        if self.moa_cny < 0:
            raise ValueError(f"起订额不能为负数：{self.moa_cny}")


@dataclass(frozen=True)
class SystemOnOrder:
    """本系统已提交、待审批、已批准且尚未出现在 WMS 的采购单行（R-14）。"""

    po_no: str
    qty: int

    def __post_init__(self) -> None:
        if self.qty < 0:
            raise ValueError(f"采购单 {self.po_no} 的在途数量不能为负数：{self.qty}")


@dataclass(frozen=True)
class ProductInput:
    sku: str
    product_name: str
    status: str
    unit_cost_cny: Decimal
    min_qty: int
    max_qty: int
    on_hand_qty: int
    wms_on_order_qty: int
    system_on_order: list[SystemOnOrder]
    qty_sold_28d: int

    def __post_init__(self) -> None:
        if self.status not in PRODUCT_STATUSES:
            raise ValueError(f"商品 {self.sku} 的状态不合法：{self.status}")
        if not isinstance(self.unit_cost_cny, Decimal):
            raise TypeError(f"商品 {self.sku} 的单价必须是 Decimal")
        if self.unit_cost_cny <= 0:
            raise ValueError(f"商品 {self.sku} 的单价必须大于 0：{self.unit_cost_cny}")
        quantities = (
            self.min_qty,
            self.max_qty,
            self.on_hand_qty,
            self.wms_on_order_qty,
        )
        if min(quantities) < 0 or self.qty_sold_28d < 0:
            raise ValueError(f"商品 {self.sku} 的数量不能为负数")
        if self.min_qty <= 0:
            raise ValueError(
                f"商品 {self.sku} 的最低库存必须大于 0，否则无法计算覆盖率"
            )
        if self.min_qty > self.max_qty:
            raise ValueError(
                f"商品 {self.sku} 的最低库存 {self.min_qty} 大于最高库存 {self.max_qty}"
            )


@dataclass(frozen=True)
class SupplierInput:
    supplier_id: str
    supplier_name: str
    moas: list[MoaInput]
    products: list[ProductInput]


@dataclass(frozen=True)
class EngineInput:
    check_date: date
    data_synced_at: datetime
    suppliers: list[SupplierInput]

    def __post_init__(self) -> None:
        if self.data_synced_at.tzinfo is None:
            raise ValueError("数据同步时间必须带时区")


# ---------- 输出 ----------


@dataclass(frozen=True)
class MoaApplied:
    moa_cny: Decimal
    effective_from: date


@dataclass(frozen=True)
class SupplierMoaInfo:
    """`moas_applied` 的元素：每家供应商当天所用起订额和下一条（AC-17、AC-22）。"""

    supplier_id: str
    supplier_name: str
    moa: MoaApplied | None
    next_moa: MoaInput | None


@dataclass(frozen=True)
class PlanLine:
    sku: str
    product_name: str
    line_type: str
    qty: int
    unit_cost_cny: Decimal
    amount_cny: Decimal
    cover_ratio: Decimal
    room_qty: int
    reason: str


@dataclass(frozen=True)
class ExcludedProduct:
    sku: str
    product_name: str
    reason_code: str


@dataclass(frozen=True)
class NotReplenished:
    supplier_id: str
    sku: str
    product_name: str
    reason_code: str
    po_nos: list[str]
    reason: str


@dataclass(frozen=True)
class SupplierPlan:
    supplier_id: str
    supplier_name: str
    moa: MoaApplied
    next_moa: MoaInput | None
    lines: list[PlanLine]
    triggered_total_cny: Decimal
    total_cny: Decimal
    meets_moa: bool
    gap_cny: Decimal
    needs_approval: bool
    options: list[str]
    excluded: list[ExcludedProduct]


@dataclass(frozen=True)
class EngineOutput:
    check_date: date
    data_synced_at: datetime
    data_stale: bool
    suppliers: list[SupplierPlan]
    not_replenished: list[NotReplenished]
    moas_applied: list[SupplierMoaInfo] = field(default_factory=list)
