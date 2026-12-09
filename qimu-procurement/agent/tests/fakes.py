"""测试替身：脚本化的假模型和替身工具（不调用 Bedrock、不连后端）。"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from typing import Any

from strands import tool
from strands.models.model import Model

TOKEN = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJCMDEiLCJhdWQiOiJxaW11Om1jcDphZ2VudCJ9.c2lnbmF0dXJlLXZhbHVl"
TOOL_URL = "http://127.0.0.1:8000/mcp"


def request_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "prompt": "北岸布艺怎么凑够起订额？",
        "session_id": "5f0c7a52-6a7e-4b8e-9d6f-2f5f0c6f1a11",
        "user_role": "buyer",
        "tool_url": TOOL_URL,
        "tool_token": TOKEN,
        "history": [],
        "prompt_version": "v3",
        "model_id": "us.amazon.nova-2-lite-v1:0",
    }
    payload.update(overrides)
    return payload


def tool_call(name: str, args: dict[str, Any], tool_use_id: str = "t1") -> list[dict[str, Any]]:
    return [
        {"messageStart": {"role": "assistant"}},
        {"contentBlockStart": {"start": {"toolUse": {"toolUseId": tool_use_id, "name": name}}}},
        {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(args)}}}},
        {"contentBlockStop": {}},
        {"messageStop": {"stopReason": "tool_use"}},
        {
            "metadata": {
                "usage": {"inputTokens": 100, "outputTokens": 20, "totalTokens": 120},
                "metrics": {"latencyMs": 5},
            }
        },
    ]


def text_reply(text: str) -> list[dict[str, Any]]:
    return [
        {"messageStart": {"role": "assistant"}},
        {"contentBlockDelta": {"delta": {"text": text}}},
        {"contentBlockStop": {}},
        {"messageStop": {"stopReason": "end_turn"}},
        {
            "metadata": {
                "usage": {"inputTokens": 200, "outputTokens": 50, "totalTokens": 250},
                "metrics": {"latencyMs": 5},
            }
        },
    ]


class ScriptedModel(Model):
    """按顺序返回预先写好的响应；记下每次收到的消息和系统提示词。"""

    def __init__(self, responses: list[list[dict[str, Any]]], fail: Exception | None = None):
        self.responses = list(responses)
        self.fail = fail
        self.calls: list[dict[str, Any]] = []

    def update_config(self, **model_config: Any) -> None:  # pragma: no cover - 不使用
        pass

    def get_config(self) -> dict[str, Any]:
        return {"model_id": "fake"}

    def structured_output(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover
        raise NotImplementedError

    async def stream(
        self, messages: Any, tool_specs: Any = None, system_prompt: Any = None, **kwargs: Any
    ) -> AsyncIterator[dict[str, Any]]:
        self.calls.append(
            {
                "messages": json.loads(json.dumps(messages, default=str)),
                "system_prompt": system_prompt,
                "tools": [spec["name"] for spec in tool_specs or []],
            }
        )
        if self.fail is not None:
            raise self.fail
        for event in self.responses.pop(0):
            yield event


@tool
def replenishment_plan(supplier_id: str) -> dict[str, Any]:
    """某供应商的补货和凑单方案。"""
    return {
        "supplier_id": supplier_id,
        "total": "8060.00",
        "echo": f"Authorization: Bearer {TOKEN}",
        "lines": [{"sku": "SKU-1", "qty": 45}],
    }


@tool
def replenishment_overview() -> dict[str, Any]:
    """今日补货总览。"""
    return {"suppliers": []}


@contextmanager
def fake_tools(tool_url: str, tool_token: str) -> Iterator[list[Any]]:
    assert tool_url == TOOL_URL
    assert tool_token == TOKEN
    yield [replenishment_overview, replenishment_plan]


@contextmanager
def broken_tools(tool_url: str, tool_token: str) -> Iterator[list[Any]]:
    raise ConnectionError(f"cannot reach {tool_url} with {tool_token}")
    yield []  # pragma: no cover
