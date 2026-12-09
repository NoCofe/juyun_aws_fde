"""聊天与草稿来源公开结构。"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.knowledge.schemas import KnowledgeSource

MAX_MESSAGE_LENGTH = 1000
SESSION_ID = r"^[A-Za-z0-9-]+$"


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)]
    context: Annotated[str, Field(max_length=128)] | None = None
    # 同一页面多轮对话沿用服务端返回的会话编号；只能续接本人的会话。
    session_id: Annotated[str, Field(min_length=8, max_length=64, pattern=SESSION_ID)] | None = None

    @field_validator("message")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("请填写问题")
        return value


Source = KnowledgeSource


class Link(BaseModel):
    label: str
    href: str


class StepBrief(BaseModel):
    """本轮用到的模型调用和工具调用简表，供页面显示依据。"""

    type: Literal["model", "tool", "guard"]
    name: str
    duration_ms: int
    error: bool = False


class ChatReply(BaseModel):
    reply: str
    sources: list[Source] = Field(default_factory=list)
    links: list[Link] = Field(default_factory=list)
    context: str | None = None
    session_id: str | None = None
    turn_id: str | None = None
    steps: list[StepBrief] = Field(default_factory=list)


class DraftTrace(BaseModel):
    po_no: str
    source: Literal["CHAT", "WEB"]
    question: str | None
    actor_id: str
    generated_at: datetime
