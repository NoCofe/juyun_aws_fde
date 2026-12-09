"""运行记录接口的公开结构（W4 运行记录页面、W3 评估读取）。"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel


class StepView(BaseModel):
    step_id: str
    seq: int
    type: Literal["model", "tool", "guard"]
    name: str
    input_summary: str
    output_summary: str
    started_at: datetime
    duration_ms: int
    input_tokens: int | None
    output_tokens: int | None
    error: str | None
    # W8 Step 51a：model 模型自主，rule_first 后端规则优先代执行；facts 为脱敏的必要工具事实。
    caller: Literal["model", "rule_first"] = "model"
    facts: dict[str, Any] | None = None


class TurnView(BaseModel):
    turn_id: str
    turn_no: int
    user_message: str
    reply: str
    may_draft: bool
    po_no: str | None
    trace_id: str | None
    status: Literal["ok", "error", "refused"]
    error: str | None
    duration_ms: int
    input_tokens: int
    output_tokens: int
    created_at: datetime
    steps: list[StepView]


class SessionSummary(BaseModel):
    session_id: str
    user_id: str
    user_name: str | None
    user_role: str
    mode: Literal["rules", "agent-local", "agentcore"]
    prompt_version: str
    model_id: str
    started_at: datetime
    last_active_at: datetime
    turn_count: int
    total_input_tokens: int
    total_output_tokens: int
    last_status: Literal["ok", "error", "refused"] | None


class SessionList(BaseModel):
    items: list[SessionSummary]
    page: int
    page_size: int
    total: int


class SessionDetail(SessionSummary):
    turns: list[TurnView]
