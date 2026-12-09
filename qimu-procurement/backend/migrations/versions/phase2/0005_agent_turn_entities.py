"""二期：agent_turn 增加本轮工具结果的关键实体（多轮上下文和回答核对）。

Revision ID: 0005_agent_turn_entities
Revises: 0004_agent_runs
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_agent_turn_entities"
down_revision = "0004_agent_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_turn", sa.Column("tool_entities", sa.Text()))


def downgrade() -> None:
    with op.batch_alter_table("agent_turn") as batch:
        batch.drop_column("tool_entities")
