"""Agent 运行记录的三张表：agent_session、agent_turn、agent_step（FR7.2）。

登记在 Base.metadata 里，恢复初始数据时随其他表一起重建（即清空）。
摘要字段只保存截断后的文字，不保存令牌。
"""

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import AwareDateTime

MODES = ("rules", "agent-local", "agentcore")
TURN_STATUSES = ("ok", "error", "refused")
# guard：后端在回答发出前做的确定性核对（Step 37），不是 Agent 返回的步骤。
STEP_TYPES = ("model", "tool", "guard")
CALLERS = ("model", "rule_first")


class AgentSession(Base):
    __tablename__ = "agent_session"

    session_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("app_user.user_id"), index=True)
    user_role: Mapped[str] = mapped_column(String(16))
    mode: Mapped[str] = mapped_column(String(16))  # rules | agent-local | agentcore
    prompt_version: Mapped[str] = mapped_column(String(16))
    model_id: Mapped[str] = mapped_column(String(128))
    started_at: Mapped[datetime] = mapped_column(AwareDateTime())
    last_active_at: Mapped[datetime] = mapped_column(AwareDateTime())
    turn_count: Mapped[int] = mapped_column(Integer, default=0)
    total_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_output_tokens: Mapped[int] = mapped_column(Integer, default=0)


class AgentTurn(Base):
    __tablename__ = "agent_turn"

    turn_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("agent_session.session_id"), index=True)
    turn_no: Mapped[int] = mapped_column(Integer)
    user_message: Mapped[str] = mapped_column(Text)
    reply: Mapped[str] = mapped_column(Text)
    may_draft: Mapped[bool] = mapped_column(Boolean)
    # 本轮生成的草稿单号；不设外键，模拟操作清空采购单时不受影响。
    po_no: Mapped[str | None] = mapped_column(String(32), index=True)
    trace_id: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16))  # ok | error | refused
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int] = mapped_column(Integer)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(AwareDateTime())
    # 本轮工具结果中的关键实体（供应商编号和名称、单号），JSON；供下一轮历史和回答核对使用。
    tool_entities: Mapped[str | None] = mapped_column(Text)


class AgentStep(Base):
    __tablename__ = "agent_step"

    step_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    turn_id: Mapped[str] = mapped_column(ForeignKey("agent_turn.turn_id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    step_type: Mapped[str] = mapped_column("type", String(8))  # model | tool | guard
    name: Mapped[str] = mapped_column(String(128))
    input_summary: Mapped[str] = mapped_column(Text)
    output_summary: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(AwareDateTime())
    duration_ms: Mapped[int] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    # W8 Step 51a：谁发起了这一步（model 模型自主，rule_first 后端规则优先代执行），以及
    # 工具步骤脱敏后的必要事实（JSON 文本，由后端按登录用户的可见范围重新查询得到）。
    caller: Mapped[str] = mapped_column(String(16), default="model", server_default="model")
    facts: Mapped[str | None] = mapped_column(Text)
