"""U1 后端核心：账号、会话和主数据表。

Revision ID: 0001_core
Revises:
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.db.types import AwareDateTime, Money

revision: str = "0001_core"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "app_user",
        sa.Column("user_id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("title", sa.String(64), nullable=True),
        sa.Column("password_hash", sa.String(256), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", AwareDateTime(), nullable=False),
    )
    op.create_table(
        "session",
        sa.Column("session_id", sa.String(32), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(32), sa.ForeignKey("app_user.user_id"), nullable=False),
        sa.Column("created_at", AwareDateTime(), nullable=False),
        sa.Column("expires_at", AwareDateTime(), nullable=False),
    )
    op.create_index("ix_session_token_hash", "session", ["token_hash"], unique=True)
    op.create_index("ix_session_user_id", "session", ["user_id"])
    op.create_table(
        "supplier",
        sa.Column("supplier_id", sa.String(16), primary_key=True),
        sa.Column("supplier_name", sa.String(64), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("buyer_id", sa.String(32), sa.ForeignKey("app_user.user_id"), nullable=False),
    )
    op.create_index("ix_supplier_buyer_id", "supplier", ["buyer_id"])
    op.create_table(
        "product",
        sa.Column("sku", sa.String(16), primary_key=True),
        sa.Column("product_name", sa.String(128), nullable=False),
        sa.Column(
            "supplier_id", sa.String(16), sa.ForeignKey("supplier.supplier_id"), nullable=False
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("unit_cost_cny", Money(), nullable=False),
    )
    op.create_index("ix_product_supplier_id", "product", ["supplier_id"])
    op.create_table(
        "supplier_moa",
        sa.Column(
            "supplier_id", sa.String(16), sa.ForeignKey("supplier.supplier_id"), primary_key=True
        ),
        sa.Column("effective_from", sa.Date(), primary_key=True),
        sa.Column("moa_cny", Money(), nullable=False),
        sa.Column("updated_by", sa.String(32), nullable=True),
    )
    op.create_table(
        "inventory_snapshot",
        sa.Column("snapshot_date", sa.Date(), primary_key=True),
        sa.Column("sku", sa.String(16), primary_key=True),
        sa.Column("warehouse_id", sa.String(16), nullable=False),
        sa.Column("min_qty", sa.Integer(), nullable=False),
        sa.Column("max_qty", sa.Integer(), nullable=False),
        sa.Column("on_hand_qty", sa.Integer(), nullable=False),
        sa.Column("on_order_qty", sa.Integer(), nullable=False),
    )
    op.create_table(
        "wms_po_line",
        sa.Column("wms_po_id", sa.String(32), primary_key=True),
        sa.Column("sku", sa.String(16), primary_key=True),
        sa.Column("supplier_id", sa.String(16), nullable=False),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("source_ref", sa.String(32), nullable=True),
    )
    op.create_index("ix_wms_po_line_supplier_id", "wms_po_line", ["supplier_id"])
    op.create_index("ix_wms_po_line_source_ref", "wms_po_line", ["source_ref"])
    op.create_table(
        "sales_28d",
        sa.Column("sku", sa.String(16), primary_key=True),
        sa.Column("period", sa.String(32), nullable=False),
        sa.Column("qty_sold_28d", sa.Integer(), nullable=False),
    )
    op.create_table(
        "sync_log",
        sa.Column("source_system", sa.String(16), primary_key=True),
        sa.Column("synced_at", AwareDateTime(), nullable=False),
        sa.Column("updated_by", sa.String(32), nullable=True),
    )
    op.create_table(
        "check_date",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("check_date", sa.Date(), nullable=False),
    )


def downgrade() -> None:
    for table in (
        "check_date",
        "sync_log",
        "sales_28d",
        "wms_po_line",
        "inventory_snapshot",
        "supplier_moa",
        "product",
        "supplier",
        "session",
        "app_user",
    ):
        op.drop_table(table)
