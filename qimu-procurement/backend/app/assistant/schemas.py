"""聊天与草稿来源公开结构。"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.knowledge.schemas import KnowledgeSource

MAX_MESSAGE_LENGTH = 1000


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)]
    context: Annotated[str, Field(max_length=128)] | None = None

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


class ChatReply(BaseModel):
    reply: str
    sources: list[Source] = Field(default_factory=list)
    links: list[Link] = Field(default_factory=list)
    context: str | None = None


class DraftTrace(BaseModel):
    po_no: str
    source: Literal["CHAT", "WEB"]
    question: str | None
    actor_id: str
    generated_at: datetime
