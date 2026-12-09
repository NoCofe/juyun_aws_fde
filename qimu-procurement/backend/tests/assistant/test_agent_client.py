"""Agent 调用适配层（契约 5）：本机 HTTP 和 AgentCore 两种方式，替身代替网络和 AWS。"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from botocore.exceptions import ReadTimeoutError

from app.assistant import agent_client
from app.assistant.agent_client import AgentUnavailable

ARN = "arn:aws:bedrock-agentcore:us-east-1:123456789012:runtime/QimuProcurementAgent-abc123"
SESSION_ID = "0b6f4c1e-9f8a-4f55-9d55-3f0d6c7f2a11"
PAYLOAD = {"prompt": "今天该补哪些货？", "session_id": SESSION_ID, "tool_token": "secret"}
CONTRACT = {
    "reply": "好的",
    "steps": [
        {
            "type": "tool",
            "name": "replenishment_overview",
            "input_summary": "{}",
            "output_summary": "{}",
            "started_at": "2026-12-08T10:00:00",
            "duration_ms": 5,
            "input_tokens": None,
            "output_tokens": None,
            "error": None,
        }
    ],
    "usage": {"input_tokens": 10, "output_tokens": 2},
    "model_id": "us.amazon.nova-2-lite-v1:0",
    "prompt_version": "v3",
    "trace_id": None,
}


def settings(mode: str, **extra: Any) -> SimpleNamespace:
    values = {
        "assistant_mode": mode,
        "agent_local_url": "http://127.0.0.1:8080/invocations",
        "agent_runtime_arn": ARN,
        "agent_qualifier": "STAGING",
        "agent_region": "us-east-1",
        **extra,
    }
    return SimpleNamespace(**values)


def test_local_mode_posts_contract_and_parses_response(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: dict[str, Any] = {}

    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        sent.update(url=url, **kwargs)
        return httpx.Response(200, json=CONTRACT)

    monkeypatch.setattr(agent_client, "get_settings", lambda: settings("agent-local"))
    monkeypatch.setattr(agent_client.httpx, "post", fake_post)
    result = agent_client.invoke_agent(PAYLOAD, SESSION_ID)
    assert sent["url"] == "http://127.0.0.1:8080/invocations"
    assert sent["json"] == PAYLOAD
    assert sent["timeout"].read == 60
    assert result.reply == "好的" and result.usage.input_tokens == 10
    # 没有时区的时间按 UTC 处理，保证能写进带时区的列。
    assert result.steps[0].started_at == datetime(2026, 12, 8, 10, tzinfo=UTC)


@pytest.mark.parametrize(
    "outcome,code",
    [
        (httpx.ReadTimeout("slow"), "AGENT_TIMEOUT"),
        (httpx.ConnectError("refused"), "AGENT_UNREACHABLE"),
        (httpx.Response(500, json={"error": "boom"}), "AGENT_HTTP_ERROR"),
        (httpx.Response(200, content=b"not json"), "AGENT_BAD_RESPONSE"),
        (httpx.Response(200, json={"reply": ""}), "AGENT_BAD_RESPONSE"),
    ],
)
def test_local_failures_raise_coded_errors(
    monkeypatch: pytest.MonkeyPatch, outcome: Any, code: str
) -> None:
    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(agent_client, "get_settings", lambda: settings("agent-local"))
    monkeypatch.setattr(agent_client.httpx, "post", fake_post)
    with pytest.raises(AgentUnavailable) as raised:
        agent_client.invoke_agent(PAYLOAD, SESSION_ID)
    assert raised.value.code == code


class FakeRuntime:
    def __init__(self, body: bytes = b"", error: Exception | None = None) -> None:
        self.stream = BytesIO(body or json.dumps(CONTRACT).encode())
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def invoke_agent_runtime(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return {"statusCode": 200, "contentType": "application/json", "response": self.stream}


def test_agentcore_mode_uses_session_and_qualifier(monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = FakeRuntime()
    monkeypatch.setattr(agent_client, "get_settings", lambda: settings("agentcore"))
    monkeypatch.setattr(agent_client, "_client", lambda region: runtime)
    result = agent_client.invoke_agent(PAYLOAD, SESSION_ID)
    call = runtime.calls[0]
    assert call["agentRuntimeArn"] == ARN
    assert call["runtimeSessionId"] == SESSION_ID and len(SESSION_ID) >= 33
    assert call["qualifier"] == "STAGING"
    assert json.loads(call["payload"]) == PAYLOAD
    assert result.model_id == "us.amazon.nova-2-lite-v1:0"
    assert runtime.stream.closed


@pytest.mark.parametrize(
    "runtime_settings,error,code",
    [
        ({"agent_runtime_arn": None}, None, "AGENT_NOT_CONFIGURED"),
        ({"agent_region": "us-west-2"}, None, "AGENT_NOT_CONFIGURED"),
        ({}, ReadTimeoutError(endpoint_url="https://x"), "AGENT_TIMEOUT"),
    ],
)
def test_agentcore_failures_raise_coded_errors(
    monkeypatch: pytest.MonkeyPatch,
    runtime_settings: dict[str, Any],
    error: Exception | None,
    code: str,
) -> None:
    runtime = FakeRuntime(error=error)
    monkeypatch.setattr(
        agent_client, "get_settings", lambda: settings("agentcore", **runtime_settings)
    )
    monkeypatch.setattr(agent_client, "_client", lambda region: runtime)
    with pytest.raises(AgentUnavailable) as raised:
        agent_client.invoke_agent(PAYLOAD, SESSION_ID)
    assert raised.value.code == code


def test_rules_mode_never_calls_an_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_client, "get_settings", lambda: settings("rules"))
    with pytest.raises(AgentUnavailable) as raised:
        agent_client.invoke_agent(PAYLOAD, SESSION_ID)
    assert raised.value.code == "AGENT_MODE_DISABLED"
