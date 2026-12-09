"""Agent 调用契约（代码生成计划设计要点 5，与后端 W1 共用，字段名不得各自改）。

请求：prompt、session_id、user_role、tool_url、tool_token、history、prompt_version、model_id。
响应：reply、steps、usage、model_id、prompt_version、trace_id。
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

SUMMARY_MAX_CHARS = 500
PROMPT_MAX_CHARS = 2000
HISTORY_MAX_TURNS = 20

# 执行角色也只允许这两个模型（FR8.5）；这里再挡一次，避免请求里带别的模型编号。
ALLOWED_MODELS = frozenset({"us.amazon.nova-2-lite-v1:0", "us.amazon.nova-pro-v1:0"})
PROMPT_VERSIONS = ("v1", "v2", "v3", "v4", "v5", "v6")


class InvalidRequest(ValueError):
    """请求不符合契约。message 只说明哪个字段不合规，不回显字段内容。"""


class HistoryMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: Annotated[str, Field(max_length=8000)]


class AgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    prompt: Annotated[str, Field(min_length=1, max_length=PROMPT_MAX_CHARS)]
    session_id: Annotated[str, Field(min_length=1, max_length=128)]
    user_role: Literal["buyer", "manager"]
    tool_url: Annotated[str, Field(min_length=1, max_length=2048)]
    tool_token: Annotated[str, Field(min_length=1, max_length=4096)]
    history: Annotated[list[HistoryMessage], Field(max_length=HISTORY_MAX_TURNS * 2)] = []
    prompt_version: Literal["v1", "v2", "v3", "v4", "v5", "v6"]
    model_id: str

    @field_validator("tool_url")
    @classmethod
    def http_url(cls, value: str) -> str:
        if not value.startswith(("https://", "http://")):
            raise ValueError("tool_url must be http(s)")
        return value

    @field_validator("model_id")
    @classmethod
    def allowed_model(cls, value: str) -> str:
        if value not in ALLOWED_MODELS:
            raise ValueError("model_id not allowed")
        return value


class Step(BaseModel):
    type: Literal["model", "tool"]
    name: str
    input_summary: str
    output_summary: str
    started_at: str
    duration_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0


class AgentResponse(BaseModel):
    reply: Annotated[str, Field(min_length=1)]
    steps: list[Step]
    usage: Usage
    model_id: str
    prompt_version: str
    trace_id: str | None = None


def parse_request(payload: Any) -> AgentRequest:
    """校验请求；不合规时抛 InvalidRequest，消息里只有字段名。"""
    if not isinstance(payload, dict):
        raise InvalidRequest("payload must be a JSON object")
    try:
        return AgentRequest.model_validate(payload)
    except ValidationError as err:
        fields = sorted({".".join(str(p) for p in e["loc"]) or "payload" for e in err.errors()})
        raise InvalidRequest("invalid fields: " + ", ".join(fields)) from None
