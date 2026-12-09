"""调用二期 Agent（契约 5）：本机 Agent 进程或 AgentCore Runtime。

失败时抛 ``AgentUnavailable``（带机器可读的错误码），由调用方返回说明性错误，不编造回答。
不记录对话原文、令牌或模型输出。
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated, Any, Literal

import boto3  # type: ignore[import-untyped]
import httpx
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import (  # type: ignore[import-untyped]
    BotoCoreError,
    ClientError,
    ReadTimeoutError,
)
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.core.config import get_settings

LOG = logging.getLogger(__name__)
TIMEOUT_SECONDS = 60
MAX_RESPONSE_BYTES = 1024 * 1024
_JSON = "application/json"
_RUNTIME_ARN = re.compile(
    r"arn:aws:bedrock-agentcore:(?P<region>[a-z0-9-]+):\d{12}:runtime/[A-Za-z0-9_-]+"
)


class AgentUnavailable(Exception):
    """Agent 调用失败。code 是机器可读的原因，例如 AGENT_TIMEOUT。"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class AgentStepResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # guard 只由后端的回答核对产生（app/assistant/guard.py）；Agent 返回 guard 步骤视为坏响应。
    type: Literal["model", "tool", "guard"]
    name: Annotated[str, Field(min_length=1, max_length=128)]
    input_summary: str = ""
    output_summary: str = ""
    started_at: datetime
    duration_ms: Annotated[int, Field(ge=0)] = 0
    input_tokens: Annotated[int, Field(ge=0)] | None = None
    output_tokens: Annotated[int, Field(ge=0)] | None = None
    error: str | None = None
    # 只由后端填写（W8 Step 51a）：Agent 响应里的同名字段在 AgentResponse 校验时被重置。
    caller: Literal["model", "rule_first"] = "model"
    facts: dict[str, Any] | None = None

    @field_validator("started_at")
    @classmethod
    def aware(cls, value: datetime) -> datetime:
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class AgentUsage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    input_tokens: Annotated[int, Field(ge=0)] = 0
    output_tokens: Annotated[int, Field(ge=0)] = 0


class AgentResponse(BaseModel):
    """契约 5 的响应。"""

    model_config = ConfigDict(extra="ignore")

    reply: Annotated[str, Field(min_length=1)]
    steps: list[AgentStepResult] = Field(default_factory=list)
    usage: AgentUsage = Field(default_factory=AgentUsage)
    model_id: str
    prompt_version: str
    trace_id: Annotated[str, Field(max_length=128)] | None = None

    @field_validator("steps")
    @classmethod
    def agent_steps_only(cls, steps: list[AgentStepResult]) -> list[AgentStepResult]:
        if any(step.type == "guard" for step in steps):
            raise ValueError("Agent 只能返回 model 或 tool 步骤")
        # 发起方和工具事实只由后端判定，Agent 传来的值不可信。
        return [step.model_copy(update={"caller": "model", "facts": None}) for step in steps]


def parse_response(raw: bytes) -> AgentResponse:
    if len(raw) > MAX_RESPONSE_BYTES:
        raise AgentUnavailable("AGENT_RESPONSE_TOO_LARGE")
    try:
        return AgentResponse.model_validate(json.loads(raw))
    except (ValueError, ValidationError) as err:
        raise AgentUnavailable("AGENT_BAD_RESPONSE") from err


def _invoke_local(url: str, payload: dict[str, Any]) -> bytes:
    try:
        response = httpx.post(
            url, json=payload, timeout=httpx.Timeout(TIMEOUT_SECONDS, connect=5.0)
        )
    except httpx.TimeoutException as err:
        raise AgentUnavailable("AGENT_TIMEOUT") from err
    except httpx.HTTPError as err:
        raise AgentUnavailable("AGENT_UNREACHABLE") from err
    if response.status_code != 200:
        raise AgentUnavailable("AGENT_HTTP_ERROR")
    return response.content


@lru_cache(maxsize=4)
def _client(region: str) -> Any:
    return boto3.client(
        "bedrock-agentcore",
        region_name=region,
        config=Config(
            connect_timeout=5,
            read_timeout=TIMEOUT_SECONDS,
            retries={"total_max_attempts": 1},
        ),
    )


def _invoke_agentcore(payload: dict[str, Any], session_id: str) -> bytes:
    settings = get_settings()
    arn = settings.agent_runtime_arn or ""
    match = _RUNTIME_ARN.fullmatch(arn)
    if not match or match.group("region") != settings.agent_region:
        raise AgentUnavailable("AGENT_NOT_CONFIGURED")
    try:
        response = _client(settings.agent_region).invoke_agent_runtime(
            agentRuntimeArn=arn,
            runtimeSessionId=session_id,
            qualifier=settings.agent_qualifier,
            contentType=_JSON,
            accept=_JSON,
            payload=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        )
        body = response["response"]
        try:
            if response.get("statusCode", 200) != 200:
                raise AgentUnavailable("AGENT_HTTP_ERROR")
            raw: bytes = body.read(MAX_RESPONSE_BYTES + 1)
        finally:
            body.close()
    except ReadTimeoutError as err:
        raise AgentUnavailable("AGENT_TIMEOUT") from err
    except (BotoCoreError, ClientError, KeyError, OSError, AttributeError) as err:
        raise AgentUnavailable("AGENT_UNREACHABLE") from err
    return raw


def invoke_agent(payload: dict[str, Any], session_id: str) -> AgentResponse:
    """按 QM_ASSISTANT_MODE 调用 Agent；超时 60 秒，失败抛 AgentUnavailable。"""
    settings = get_settings()
    try:
        if settings.assistant_mode == "agent-local":
            raw = _invoke_local(settings.agent_local_url, payload)
        elif settings.assistant_mode == "agentcore":
            raw = _invoke_agentcore(payload, session_id)
        else:
            raise AgentUnavailable("AGENT_MODE_DISABLED")
        return parse_response(raw)
    except AgentUnavailable as err:
        # 只记录原因码，不记录对话、令牌、AWS 原始错误或模型输出。
        LOG.warning(json.dumps({"event": "agent_invoke_failed", "code": err.code}))
        raise
