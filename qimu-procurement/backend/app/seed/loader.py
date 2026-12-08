"""从 test-data/ 导入初始数据，以及一键恢复初始数据。

数据目录规则（与 U2 测试相同）：优先 <seed_dir>/data/，不存在时读 <seed_dir>/data 2/
（旧样例格式，按 test-data/data-requirements.md 映射）。QM_SEED_DIR 直接指向一个
含 products.csv 的目录时，就用那个目录。
"""

import csv
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from sqlalchemy import Table, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.base import Base
from app.identity.models import ROLES, AppUser, UserSession
from app.identity.security import hash_password
from app.masterdata.models import (
    PRODUCT_STATUSES,
    SYNC_SOURCES,
    WMS_LINE_STATUSES,
    CheckDate,
    InventorySnapshot,
    Product,
    Sales28d,
    Supplier,
    SupplierMoa,
    SyncLog,
    WmsPoLine,
)

INITIAL_SYNCED_AT = datetime.fromisoformat("2026-12-07T06:00:00+08:00")
INITIAL_CHECK_DATE = date(2026, 12, 7)
DEFAULT_WAREHOUSE_ID = "DC01"
ADMIN_USER = {"user_id": "admin", "name": "管理员", "role": "admin", "title": "管理员测试账号"}
LEGACY_ROLE_BY_PREFIX = {"B": "buyer", "M": "manager"}


class SeedDataError(ValueError):
    """模拟数据文件缺失或内容不合规。"""


@dataclass
class SeedRows:
    users: list[dict[str, Any]] = field(default_factory=list)
    suppliers: list[Supplier] = field(default_factory=list)
    moas: list[SupplierMoa] = field(default_factory=list)
    products: list[Product] = field(default_factory=list)
    inventory: list[InventorySnapshot] = field(default_factory=list)
    wms_lines: list[WmsPoLine] = field(default_factory=list)
    sales: list[Sales28d] = field(default_factory=list)
    sync_logs: list[SyncLog] = field(default_factory=list)
    check_date: CheckDate | None = None


def resolve_data_dir(seed_dir: Path) -> Path:
    if (seed_dir / "products.csv").is_file():
        return seed_dir
    for name in ("data", "data 2"):
        candidate = seed_dir / name
        if (candidate / "products.csv").is_file():
            return candidate
    raise SeedDataError(f"找不到模拟数据：{seed_dir}/data 或 {seed_dir}/data 2")


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise SeedDataError(f"缺少模拟数据文件：{path}")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [
            {key.strip(): (value or "").strip() for key, value in row.items()}
            for row in csv.DictReader(handle)
        ]


def _field(row: dict[str, str], name: str, path: Path) -> str:
    value = row.get(name, "")
    if value == "":
        raise SeedDataError(f"{path.name}：缺少必填列 {name}，行 {row}")
    return value


def _int(row: dict[str, str], name: str, path: Path) -> int:
    value = int(_field(row, name, path))
    if value < 0:
        raise SeedDataError(f"{path.name}：{name} 不能为负数，行 {row}")
    return value


def _money(row: dict[str, str], name: str, path: Path) -> Decimal:
    try:
        return Decimal(_field(row, name, path))
    except InvalidOperation as exc:
        raise SeedDataError(f"{path.name}：{name} 不是金额，行 {row}") from exc


def _choice(row: dict[str, str], name: str, path: Path, allowed: tuple[str, ...]) -> str:
    value = _field(row, name, path)
    if value not in allowed:
        raise SeedDataError(f"{path.name}：{name} 只能是 {allowed}，行 {row}")
    return value


def _load_users(data_dir: Path) -> list[dict[str, Any]]:
    users_path = data_dir / "users.csv"
    if users_path.is_file():
        users = [
            {
                "user_id": _field(row, "user_id", users_path),
                "name": _field(row, "name", users_path),
                "role": _choice(row, "role", users_path, ROLES),
                "title": row.get("title") or None,
                "active": row.get("active", "true").lower() != "false",
            }
            for row in read_csv(users_path)
        ]
    else:
        users = [
            _legacy_user(row, data_dir / "buyers.csv") for row in read_csv(data_dir / "buyers.csv")
        ]
    if not any(user["user_id"] == ADMIN_USER["user_id"] for user in users):
        users.append({**ADMIN_USER, "active": True})
    return users


def _legacy_user(row: dict[str, str], path: Path) -> dict[str, Any]:
    user_id = _field(row, "user_id", path)
    role = LEGACY_ROLE_BY_PREFIX.get(user_id[:1])
    if role is None:
        raise SeedDataError(f"{path.name}：无法按编号前缀判断角色：{user_id}")
    return {
        "user_id": user_id,
        "name": _field(row, "name", path),
        "role": role,
        "title": row.get("role") or None,
        "active": True,
    }


def _load_inventory(data_dir: Path) -> list[InventorySnapshot]:
    path = data_dir / "inventory_snapshot.csv"
    date_column = "snapshot_date"
    if not path.is_file():
        path, date_column = data_dir / "inventory.csv", "check_date"
    rows = []
    for row in read_csv(path):
        item = InventorySnapshot(
            snapshot_date=date.fromisoformat(_field(row, date_column, path)),
            sku=_field(row, "sku", path),
            warehouse_id=row.get("warehouse_id") or DEFAULT_WAREHOUSE_ID,
            min_qty=_int(row, "min_qty", path),
            max_qty=_int(row, "max_qty", path),
            on_hand_qty=_int(row, "on_hand_qty", path),
            on_order_qty=_int(row, "on_order_qty", path),
        )
        if item.min_qty > item.max_qty:
            raise SeedDataError(f"{path.name}：min_qty 大于 max_qty，行 {row}")
        rows.append(item)
    return rows


def _load_sync_logs(data_dir: Path) -> list[SyncLog]:
    path = data_dir / "sync_log.csv"
    if not path.is_file():
        return [
            SyncLog(source_system=source, synced_at=INITIAL_SYNCED_AT) for source in SYNC_SOURCES
        ]
    return [
        SyncLog(
            source_system=_choice(row, "source_system", path, SYNC_SOURCES),
            synced_at=datetime.fromisoformat(_field(row, "synced_at", path)),
            updated_by=row.get("updated_by") or None,
        )
        for row in read_csv(path)
    ]


def _load_check_date(data_dir: Path) -> CheckDate:
    path = data_dir / "check_date.csv"
    if not path.is_file():
        return CheckDate(id=1, check_date=INITIAL_CHECK_DATE)
    rows = read_csv(path)
    if len(rows) != 1:
        raise SeedDataError(f"{path.name}：必须正好 1 行")
    return CheckDate(id=1, check_date=date.fromisoformat(_field(rows[0], "check_date", path)))


def _simple_loaders(data_dir: Path) -> dict[str, Callable[[], list[Any]]]:
    def suppliers() -> list[Supplier]:
        path = data_dir / "suppliers.csv"
        return [
            Supplier(
                supplier_id=_field(row, "supplier_id", path),
                supplier_name=_field(row, "supplier_name", path),
                category=_field(row, "category", path),
                buyer_id=_field(row, "buyer_id", path),
            )
            for row in read_csv(path)
        ]

    def moas() -> list[SupplierMoa]:
        path = data_dir / "supplier_moa.csv"
        return [
            SupplierMoa(
                supplier_id=_field(row, "supplier_id", path),
                effective_from=date.fromisoformat(_field(row, "effective_from", path)),
                moa_cny=_money(row, "moa_cny", path),
                updated_by=row.get("updated_by") or None,
            )
            for row in read_csv(path)
        ]

    def products() -> list[Product]:
        path = data_dir / "products.csv"
        return [
            Product(
                sku=_field(row, "sku", path),
                product_name=_field(row, "product_name", path),
                supplier_id=_field(row, "supplier_id", path),
                status=_choice(row, "status", path, PRODUCT_STATUSES),
                unit_cost_cny=_money(row, "unit_cost_cny", path),
            )
            for row in read_csv(path)
        ]

    def wms_lines() -> list[WmsPoLine]:
        path = data_dir / "wms_po_line.csv"
        return [
            WmsPoLine(
                wms_po_id=_field(row, "wms_po_id", path),
                supplier_id=_field(row, "supplier_id", path),
                sku=_field(row, "sku", path),
                qty=_int(row, "qty", path),
                status=_choice(row, "status", path, WMS_LINE_STATUSES),
                source_ref=row.get("source_ref") or None,
            )
            for row in read_csv(path)
        ]

    def sales() -> list[Sales28d]:
        path = data_dir / "sales_28d.csv"
        return [
            Sales28d(
                sku=_field(row, "sku", path),
                period=_field(row, "period", path),
                qty_sold_28d=_int(row, "qty_sold_28d", path),
            )
            for row in read_csv(path)
        ]

    return {
        "suppliers": suppliers,
        "moas": moas,
        "products": products,
        "wms_lines": wms_lines,
        "sales": sales,
    }


def load_seed_rows(seed_dir: Path) -> SeedRows:
    """读取并校验全部模拟数据文件，不写数据库。"""
    data_dir = resolve_data_dir(seed_dir)
    rows = SeedRows(
        users=_load_users(data_dir),
        inventory=_load_inventory(data_dir),
        sync_logs=_load_sync_logs(data_dir),
        check_date=_load_check_date(data_dir),
    )
    for name, loader in _simple_loaders(data_dir).items():
        setattr(rows, name, loader())
    _check_references(rows)
    return rows


def _check_references(rows: SeedRows) -> None:
    buyers = {user["user_id"] for user in rows.users if user["role"] == "buyer"}
    supplier_ids = {supplier.supplier_id for supplier in rows.suppliers}
    for supplier in rows.suppliers:
        if supplier.buyer_id not in buyers:
            raise SeedDataError(f"suppliers.csv：{supplier.supplier_id} 的 buyer_id 不是采购员")
    for product in rows.products:
        if product.supplier_id not in supplier_ids:
            raise SeedDataError(f"products.csv：{product.sku} 的供应商不存在")


def seed_database(db: Session, rows: SeedRows, password: str) -> None:
    """把模拟数据写进（空的）表；账号密码只保存 PBKDF2 哈希。"""
    now = datetime.now(UTC)
    db.add_all(
        AppUser(
            user_id=user["user_id"],
            name=user["name"],
            role=user["role"],
            title=user["title"],
            active=user["active"],
            password_hash=hash_password(password),
            created_at=now,
        )
        for user in rows.users
    )
    db.flush()
    for group in (
        rows.suppliers,
        rows.products,
        rows.moas,
        rows.inventory,
        rows.wms_lines,
        rows.sales,
        rows.sync_logs,
    ):
        db.add_all(group)
        db.flush()
    if rows.check_date is not None:
        db.add(rows.check_date)
    db.flush()


def _rebuild_tables(db: Session) -> None:
    """删除并重建 Base.metadata 中登记的全部表（含其他单元以后登记的表）。"""
    connection = db.connection()
    tables: list[Table] = list(Base.metadata.sorted_tables)
    Base.metadata.drop_all(connection, tables=tables)
    Base.metadata.create_all(connection, tables=tables)


def reset_initial_data(db: Session) -> None:
    """恢复初始数据：重建全部表、重新导入 test-data，并提交（FR13.3、FR14.1）。

    当前有效的登录会话保留下来（账号编号不变），恢复数据的管理员不用重新登录。
    """
    settings = get_settings()
    rows = load_seed_rows(settings.seed_dir)
    kept_sessions = [
        {
            column: getattr(item, column)
            for column in ("session_id", "token_hash", "user_id", "created_at", "expires_at")
        }
        for item in _existing_sessions(db)
    ]
    _rebuild_tables(db)
    seed_database(db, rows, settings.demo_password.get_secret_value())
    user_ids = {user["user_id"] for user in rows.users}
    db.add_all(UserSession(**item) for item in kept_sessions if item["user_id"] in user_ids)
    db.commit()


def _existing_sessions(db: Session) -> list[UserSession]:
    if not db.connection().dialect.has_table(db.connection(), UserSession.__tablename__):
        return []
    sessions = list(db.scalars(select(UserSession)))
    db.expunge_all()
    return sessions
