"""二期 W8：agent_step 增加发起方（caller）和脱敏的必要工具事实（facts）。

caller：model（模型自主选工具）或 rule_first（后端规则优先代执行），默认 model。
facts：JSON 文本，可空；只含本人可见的必要业务事实，不含令牌。

Revision ID: 0006_agent_step_facts
Revises: 0005_agent_turn_entities
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_agent_step_facts"
down_revision = "0005_agent_turn_entities"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agent_step",
        sa.Column("caller", sa.String(16), nullable=False, server_default="model"),
    )
    op.add_column("agent_step", sa.Column("facts", sa.Text()))


def downgrade() -> None:
    with op.batch_alter_table("agent_step") as batch:
        batch.drop_column("facts")
        batch.drop_column("caller")
