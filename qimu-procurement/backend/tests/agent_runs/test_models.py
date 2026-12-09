"""运行记录三张表：迁移建表齐全；恢复初始数据后清空（FR7.2）。"""

from datetime import UTC, datetime

from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from app.agent_runs.models import AgentSession, AgentStep, AgentTurn
from app.core.config import BACKEND_DIR
from app.db.session import get_engine
from app.seed.loader import reset_initial_data

AGENT_TABLES = {"agent_session", "agent_turn", "agent_step"}


def test_migration_creates_agent_run_tables(empty_db_url: str) -> None:
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    inspector = inspect(get_engine())
    assert set(inspector.get_table_names()) >= AGENT_TABLES
    step_columns = {column["name"] for column in inspector.get_columns("agent_step")}
    assert {"type", "input_summary", "output_summary", "duration_ms"} <= step_columns
    turn_columns = {column["name"] for column in inspector.get_columns("agent_turn")}
    assert {"may_draft", "po_no", "trace_id", "status", "tool_entities"} <= turn_columns


def _add_run(db: Session) -> None:
    now = datetime.now(UTC)
    db.add(
        AgentSession(
            session_id="s-1",
            user_id="B01",
            user_role="buyer",
            mode="agent-local",
            prompt_version="v3",
            model_id="us.amazon.nova-2-lite-v1:0",
            started_at=now,
            last_active_at=now,
            turn_count=1,
            total_input_tokens=10,
            total_output_tokens=5,
        )
    )
    db.flush()
    db.add(
        AgentTurn(
            turn_id="t-1",
            session_id="s-1",
            turn_no=1,
            user_message="今天该补哪些货？",
            reply="答复",
            may_draft=False,
            status="ok",
            duration_ms=12,
            input_tokens=10,
            output_tokens=5,
            created_at=now,
        )
    )
    db.flush()
    db.add(
        AgentStep(
            step_id="st-1",
            turn_id="t-1",
            seq=1,
            step_type="tool",
            name="replenishment_overview",
            input_summary="{}",
            output_summary="{...}",
            started_at=now,
            duration_ms=3,
        )
    )
    db.commit()


def test_reset_initial_data_clears_agent_runs(db: Session) -> None:
    _add_run(db)
    assert db.scalar(select(func.count()).select_from(AgentStep)) == 1
    reset_initial_data(db)
    for model in (AgentSession, AgentTurn, AgentStep):
        assert db.scalar(select(func.count()).select_from(model)) == 0
