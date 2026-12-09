"""把 Strands 的模型调用和工具调用记录成契约 5 的 steps。

摘要截断到 500 字，并去掉令牌：请求里的 tool_token 原文、`Bearer xxx`、JWT 形状的字符串。
"""

from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime
from typing import Any

from strands.hooks import (
    AfterModelCallEvent,
    AfterToolCallEvent,
    BeforeModelCallEvent,
    BeforeToolCallEvent,
    HookProvider,
    HookRegistry,
)

from qimu_agent.contract import SUMMARY_MAX_CHARS, Step, Usage

REDACTED = "[已隐藏]"
_BEARER = re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]+")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\b")


def redact(text: str, secrets: tuple[str, ...] = ()) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, REDACTED)
    text = _BEARER.sub("Bearer " + REDACTED, text)
    return _JWT.sub(REDACTED, text)


def summarize(value: Any, secrets: tuple[str, ...] = ()) -> str:
    """转成字符串、去掉令牌、截断到 500 字（先去令牌再截断，截断不会留下半个令牌）。"""
    raw = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    text = redact(raw, secrets)
    if len(text) > SUMMARY_MAX_CHARS:
        text = text[: SUMMARY_MAX_CHARS - 1] + "…"
    return text


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _tool_result_text(result: dict[str, Any]) -> str:
    parts: list[str] = []
    for block in result.get("content", []) or []:
        if "text" in block:
            parts.append(str(block["text"]))
        elif "json" in block:
            parts.append(json.dumps(block["json"], ensure_ascii=False, default=str))
    return "\n".join(parts)


def _model_output_text(message: dict[str, Any]) -> str:
    parts: list[str] = []
    for block in message.get("content", []) or []:
        if "text" in block:
            parts.append(str(block["text"]))
        elif "toolUse" in block:
            parts.append("调用工具 " + str(block["toolUse"].get("name", "")))
    return "；".join(parts)


class StepRecorder(HookProvider):
    """按时间顺序记录每次模型调用和工具调用。一个实例只用于一轮对话。"""

    def __init__(self, model_id: str, secrets: tuple[str, ...]) -> None:
        self.model_id = model_id
        self.secrets = secrets
        self.steps: list[Step] = []
        self.usage = Usage()
        self._model_started: tuple[str, float] | None = None
        self._tool_started: dict[str, tuple[str, float]] = {}

    def register_hooks(self, registry: HookRegistry, **_: Any) -> None:
        registry.add_callback(BeforeModelCallEvent, self._before_model)
        registry.add_callback(AfterModelCallEvent, self._after_model)
        registry.add_callback(BeforeToolCallEvent, self._before_tool)
        registry.add_callback(AfterToolCallEvent, self._after_tool)

    def add_error_step(self, kind: str, name: str, error: str) -> None:
        self.steps.append(
            Step(
                type="tool" if kind == "tool" else "model",
                name=name,
                input_summary="",
                output_summary="",
                started_at=_now_iso(),
                duration_ms=0,
                error=summarize(error, self.secrets),
            )
        )

    def _before_model(self, event: BeforeModelCallEvent) -> None:
        self._model_started = (_now_iso(), time.monotonic())

    def _after_model(self, event: AfterModelCallEvent) -> None:
        started_at, t0 = self._model_started or (_now_iso(), time.monotonic())
        self._model_started = None
        messages = event.agent.messages
        input_summary = f"消息 {len(messages)} 条"
        output_summary, error = "", None
        input_tokens = output_tokens = None
        if event.stop_response is not None:
            message = event.stop_response.message
            output_summary = summarize(_model_output_text(message), self.secrets)
            usage = (message.get("metadata") or {}).get("usage") or {}
            input_tokens = int(usage.get("inputTokens", 0))
            output_tokens = int(usage.get("outputTokens", 0))
            self.usage.input_tokens += input_tokens
            self.usage.output_tokens += output_tokens
        if event.exception is not None:
            error = summarize(type(event.exception).__name__, self.secrets)
        self.steps.append(
            Step(
                type="model",
                name=self.model_id,
                input_summary=input_summary,
                output_summary=output_summary,
                started_at=started_at,
                duration_ms=int((time.monotonic() - t0) * 1000),
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                error=error,
            )
        )

    def _before_tool(self, event: BeforeToolCallEvent) -> None:
        self._tool_started[event.tool_use["toolUseId"]] = (_now_iso(), time.monotonic())

    def _after_tool(self, event: AfterToolCallEvent) -> None:
        tool_use = event.tool_use
        started_at, t0 = self._tool_started.pop(
            tool_use["toolUseId"], (_now_iso(), time.monotonic())
        )
        duration_ms = (
            int(event.duration * 1000)
            if event.duration is not None
            else int((time.monotonic() - t0) * 1000)
        )
        result = event.result or {}
        error = None
        if event.exception is not None:
            error = type(event.exception).__name__
        elif result.get("status") == "error":
            error = "TOOL_ERROR"
        self.steps.append(
            Step(
                type="tool",
                name=str(tool_use.get("name", "")),
                input_summary=summarize(tool_use.get("input", {}), self.secrets),
                output_summary=summarize(_tool_result_text(result), self.secrets),
                started_at=started_at,
                duration_ms=duration_ms,
                error=error,
            )
        )
