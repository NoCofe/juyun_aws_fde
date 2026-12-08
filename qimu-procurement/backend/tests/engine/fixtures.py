"""测试辅助：从 `test-data/` 读取模拟数据并组装 `EngineInput`，以及构造单个商品。

优先读 `test-data/data/`，不存在时读 `test-data/data 2/`。库存文件兼容两种格式：
`inventory_snapshot.csv`（列 `snapshot_date`）和 `inventory.csv`（列 `check_date`）。
WMS 在途以 `wms_po_line.csv` 中状态为 OPEN 的行为准。
"""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from app.engine.types import (
    STATUS_ACTIVE,
    EngineInput,
    MoaInput,
    ProductInput,
    SupplierInput,
    SystemOnOrder,
)

CHECK_DATE = date(2026, 12, 7)
DEFAULT_SYNCED_AT = datetime.fromisoformat("2026-12-07T06:00:00+08:00")


def _find_test_data_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "test-data"
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError("找不到 test-data 目录")


TEST_DATA_ROOT = _find_test_data_root()
ANSWER_KEY_DIR = TEST_DATA_ROOT / "answer_key"


def data_dir() -> Path:
    preferred = TEST_DATA_ROOT / "data"
    return preferred if preferred.is_dir() else TEST_DATA_ROOT / "data 2"


def read_csv(path: Path) -> list[dict[str, str]]:
    # utf-8-sig：样例文件有的带 BOM，正式数据不带，两种都能读
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _inventory_rows(directory: Path, check_date: date) -> dict[str, dict[str, str]]:
    snapshot = directory / "inventory_snapshot.csv"
    path = snapshot if snapshot.exists() else directory / "inventory.csv"
    rows = {}
    for row in read_csv(path):
        row_date = row.get("snapshot_date") or row.get("check_date")
        if row_date == check_date.isoformat():
            rows[row["sku"]] = row
    return rows


def _wms_open_on_order(directory: Path) -> dict[str, int]:
    totals: dict[str, int] = defaultdict(int)
    for row in read_csv(directory / "wms_po_line.csv"):
        if row["status"] == "OPEN":
            totals[row["sku"]] += int(row["qty"])
    return totals


def _product(
    row: dict[str, str], inventory: dict[str, str], wms: int, sold: int
) -> ProductInput:
    return ProductInput(
        sku=row["sku"],
        product_name=row["product_name"],
        status=row["status"],
        unit_cost_cny=Decimal(row["unit_cost_cny"]),
        min_qty=int(inventory["min_qty"]),
        max_qty=int(inventory["max_qty"]),
        on_hand_qty=int(inventory["on_hand_qty"]),
        wms_on_order_qty=wms,
        system_on_order=[],
        qty_sold_28d=sold,
    )


def load_engine_input(
    check_date: date = CHECK_DATE, data_synced_at: datetime = DEFAULT_SYNCED_AT
) -> EngineInput:
    """按模拟数据组装检查日的 EngineInput（本系统在途为空）。"""
    directory = data_dir()
    inventory = _inventory_rows(directory, check_date)
    wms = _wms_open_on_order(directory)
    sales = {
        r["sku"]: int(r["qty_sold_28d"]) for r in read_csv(directory / "sales_28d.csv")
    }
    products_by_supplier: dict[str, list[ProductInput]] = defaultdict(list)
    for row in read_csv(directory / "products.csv"):
        product = _product(
            row, inventory[row["sku"]], wms.get(row["sku"], 0), sales[row["sku"]]
        )
        products_by_supplier[row["supplier_id"]].append(product)
    moas_by_supplier: dict[str, list[MoaInput]] = defaultdict(list)
    for row in read_csv(directory / "supplier_moa.csv"):
        moa = MoaInput(
            Decimal(row["moa_cny"]), date.fromisoformat(row["effective_from"])
        )
        moas_by_supplier[row["supplier_id"]].append(moa)
    suppliers = [
        SupplierInput(
            supplier_id=row["supplier_id"],
            supplier_name=row["supplier_name"],
            moas=moas_by_supplier[row["supplier_id"]],
            products=products_by_supplier[row["supplier_id"]],
        )
        for row in read_csv(directory / "suppliers.csv")
    ]
    return EngineInput(
        check_date=check_date, data_synced_at=data_synced_at, suppliers=suppliers
    )


def with_system_on_order(
    engine_input: EngineInput, supplier_id: str, po_no: str, qty_by_sku: dict[str, int]
) -> EngineInput:
    """给某家供应商的商品加上本系统在途（模拟采购单已提交、WMS 还没录入）。"""
    suppliers = []
    for supplier in engine_input.suppliers:
        if supplier.supplier_id == supplier_id:
            products = [
                replace(p, system_on_order=[SystemOnOrder(po_no, qty_by_sku[p.sku])])
                if p.sku in qty_by_sku
                else p
                for p in supplier.products
            ]
            supplier = replace(supplier, products=products)
        suppliers.append(supplier)
    return replace(engine_input, suppliers=suppliers)


def make_product(**overrides: object) -> ProductInput:
    """构造一个在售商品，默认值合法；只覆盖要测试的字段。"""
    values: dict[str, object] = {
        "sku": "P9999",
        "product_name": "测试商品",
        "status": STATUS_ACTIVE,
        "unit_cost_cny": Decimal("100"),
        "min_qty": 10,
        "max_qty": 30,
        "on_hand_qty": 20,
        "wms_on_order_qty": 0,
        "system_on_order": [],
        "qty_sold_28d": 5,
    }
    values.update(overrides)
    return ProductInput(**values)  # type: ignore[arg-type]
