"""二期：Agent 运行记录（会话、轮次、步骤）。

Revision ID: 0004_agent_runs
Revises: 0003_assistant_draft_trace
"""

import sqlalchemy as sa
from alembic import op

from app.db.types import AwareDateTime

revision = "0004_agent_runs"
down_revision = "0003_assistant_draft_trace"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_session",
        sa.Column("session_id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(32), sa.ForeignKey("app_user.user_id"), nullable=False),
        sa.Column("user_role", sa.String(16), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("prompt_version", sa.String(16), nullable=False),
        sa.Column("model_id", sa.String(128), nullable=False),
        sa.Column("started_at", AwareDateTime(), nullable=False),
        sa.Column("last_active_at", AwareDateTime(), nullable=False),
        sa.Column("turn_count", sa.Integer(), nullable=False),
        sa.Column("total_input_tokens", sa.Integer(), nullable=False),
        sa.Column("total_output_tokens", sa.Integer(), nullable=False),
    )
    op.create_index("ix_agent_session_user_id", "agent_session", ["user_id"])
    op.create_table(
        "agent_turn",
        sa.Column("turn_id", sa.String(36), primary_key=True),
        sa.Column(
            "session_id",
            sa.String(36),
            sa.ForeignKey("agent_session.session_id"),
            nullable=False,
        ),
        sa.Column("turn_no", sa.Integer(), nullable=False),
        sa.Column("user_message", sa.Text(), nullable=False),
        sa.Column("reply", sa.Text(), nullable=False),
        sa.Column("may_draft", sa.Boolean(), nullable=False),
        sa.Column("po_no", sa.String(32)),
        sa.Column("trace_id", sa.String(128)),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("created_at", AwareDateTime(), nullable=False),
    )
    op.create_index("ix_agent_turn_session_id", "agent_turn", ["session_id"])
    op.create_index("ix_agent_turn_po_no", "agent_turn", ["po_no"])
    op.create_table(
        "agent_step",
        sa.Column("step_id", sa.String(36), primary_key=True),
        sa.Column("turn_id", sa.String(36), sa.ForeignKey("agent_turn.turn_id"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(8), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("input_summary", sa.Text(), nullable=False),
        sa.Column("output_summary", sa.Text(), nullable=False),
        sa.Column("started_at", AwareDateTime(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("error", sa.Text()),
    )
    op.create_index("ix_agent_step_turn_id", "agent_step", ["turn_id"])


def downgrade() -> None:
    op.drop_index("ix_agent_step_turn_id", table_name="agent_step")
    op.drop_table("agent_step")
    op.drop_index("ix_agent_turn_po_no", table_name="agent_turn")
    op.drop_index("ix_agent_turn_session_id", table_name="agent_turn")
    op.drop_table("agent_turn")
    op.drop_index("ix_agent_session_user_id", table_name="agent_session")
    op.drop_table("agent_session")
