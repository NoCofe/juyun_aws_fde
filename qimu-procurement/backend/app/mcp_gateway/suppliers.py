"""把 Agent 传来的供应商编号或名称解析成主数据里的供应商编号（Step 35）。

只做解析，不做权限判断：名称或编号在主数据里不存在时返回 ``NOT_FOUND``；存在但不归本人时，
由一期接口照常返回 ``FORBIDDEN``，且不透露对方的任何业务数据。
"""

from __future__ import annotations

import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.core.errors import AppError
from app.masterdata.models import Supplier

SUPPLIER_NOT_FOUND = (
    "没有找到这个供应商。请先用 replenishment_overview 查今日补货总览，"
    "使用其中列出的供应商编号或名称。"
)


def _normalize(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).casefold()


def _mentions(row: Supplier, text: str) -> bool:
    supplier_id = re.escape(row.supplier_id.casefold())
    return _normalize(row.supplier_name) in text or bool(
        re.search(rf"(?<![a-z0-9]){supplier_id}(?![a-z0-9])", text)
    )


def resolve_supplier_id(db: Session, value: str) -> str:
    """编号（不分大小写）或名称完全一致优先；否则文字里只提到一家供应商时取那一家。"""
    target = _normalize(value)
    rows = list(
        db.scalars(
            select(Supplier)
            .options(load_only(Supplier.supplier_id, Supplier.supplier_name))
            .order_by(Supplier.supplier_id)
        )
    )
    for row in rows:
        if target in (row.supplier_id.casefold(), _normalize(row.supplier_name)):
            return row.supplier_id
    mentioned = [row for row in rows if target and _mentions(row, target)]
    if len(mentioned) == 1:
        return mentioned[0].supplier_id
    raise AppError(404, "NOT_FOUND", SUPPLIER_NOT_FOUND)
