"""U3 采购单、采购单行、日期序列与审计记录。

Revision ID: 0002_purchase
Revises: 0001_core
"""

import sqlalchemy as sa
from alembic import op

from app.db.types import AwareDateTime, Money

revision = "0002_purchase"
down_revision = "0001_core"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "purchase_order",
        sa.Column("po_no", sa.String(32), primary_key=True),
        sa.Column(
            "supplier_id", sa.String(16), sa.ForeignKey("supplier.supplier_id"), nullable=False
        ),
        sa.Column("buyer_id", sa.String(32), sa.ForeignKey("app_user.user_id"), nullable=False),
        sa.Column("check_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("suggested_total_cny", Money(), nullable=False),
        sa.Column("current_total_cny", Money(), nullable=False),
        sa.Column("decision_amount_cny", Money(), nullable=False),
        sa.Column("moa_cny", Money(), nullable=False),
        sa.Column("moa_effective_from", sa.Date(), nullable=False),
        sa.Column("data_synced_at", AwareDateTime(), nullable=False),
        sa.Column("created_at", AwareDateTime(), nullable=False),
        sa.Column("confirmed_at", AwareDateTime()),
        sa.Column("decided_at", AwareDateTime()),
        sa.Column("approver_id", sa.String(32), sa.ForeignKey("app_user.user_id")),
        sa.Column("wms_matched_by", sa.String(32), sa.ForeignKey("app_user.user_id")),
        sa.Column("void_reason", sa.String(20)),
        sa.Column("rejection_reason", sa.Text()),
    )
    op.create_index(
        "ix_po_supplier_buyer_date", "purchase_order", ["supplier_id", "buyer_id", "check_date"]
    )
    op.create_index("ix_purchase_order_buyer_id", "purchase_order", ["buyer_id"])
    op.create_index("ix_purchase_order_status", "purchase_order", ["status"])
    op.create_table(
        "purchase_order_line",
        sa.Column("po_no", sa.String(32), sa.ForeignKey("purchase_order.po_no"), primary_key=True),
        sa.Column("sku", sa.String(16), sa.ForeignKey("product.sku"), primary_key=True),
        sa.Column("product_name", sa.String(128), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("line_type", sa.String(12), nullable=False),
        sa.Column("suggested_qty", sa.Integer(), nullable=False),
        sa.Column("room_qty", sa.Integer(), nullable=False),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.Column("unit_cost_cny", Money(), nullable=False),
        sa.Column("amount_cny", Money(), nullable=False),
        sa.Column("cover_ratio", sa.String(32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("in_wms", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "po_number_sequence",
        sa.Column("check_date", sa.Date(), primary_key=True),
        sa.Column("last_seq", sa.Integer(), nullable=False),
    )
    op.create_table(
        "audit_event",
        sa.Column("event_id", sa.String(32), primary_key=True),
        sa.Column("po_no", sa.String(32), sa.ForeignKey("purchase_order.po_no"), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("actor_id", sa.String(32), sa.ForeignKey("app_user.user_id"), nullable=False),
        sa.Column("occurred_at", AwareDateTime(), nullable=False),
        sa.Column("suggested_total_cny", Money(), nullable=False),
        sa.Column("current_total_cny", Money(), nullable=False),
        sa.Column("decision_amount_cny", Money(), nullable=False),
        sa.Column("data_synced_at", AwareDateTime(), nullable=False),
        sa.Column("moa_cny", Money(), nullable=False),
        sa.Column("moa_effective_from", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text()),
    )
    op.create_index("ix_audit_event_po_no", "audit_event", ["po_no"])


def downgrade() -> None:
    for table in ("audit_event", "po_number_sequence", "purchase_order_line", "purchase_order"):
        op.drop_table(table)
