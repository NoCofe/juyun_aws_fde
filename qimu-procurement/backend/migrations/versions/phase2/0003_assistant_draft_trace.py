"""二期：在采购单同一提交事务中保留聊天来源。

Revision ID: 0003_assistant_draft_trace
Revises: 0002_purchase
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_assistant_draft_trace"
down_revision = "0002_purchase"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("purchase_order", sa.Column("assistant_generation_question", sa.Text()))


def downgrade() -> None:
    with op.batch_alter_table("purchase_order") as batch:
        batch.drop_column("assistant_generation_question")
