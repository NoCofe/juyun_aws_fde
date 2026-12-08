"""The AWS adapter talks only to AgentCore and accepts only a read label."""

from __future__ import annotations

import json
from io import BytesIO
from types import SimpleNamespace
from typing import Any

import pytest

from app.assistant import cloud

ARN = "arn:aws:bedrock-agentcore:us-east-1:123456789012:runtime/qimu-abcdef0123"


class Client:
    def __init__(self, value: bytes, status: int = 200) -> None:
        self.stream = BytesIO(value)
        self.status = status
        self.calls: list[dict[str, Any]] = []

    def invoke_agent_runtime(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        return {
            "statusCode": self.status,
            "contentType": "application/json; charset=utf-8",
            "response": self.stream,
        }


def setup_fake(monkeypatch: pytest.MonkeyPatch, client: Client, arn: str | None = ARN) -> None:
    monkeypatch.setattr(
        cloud,
        "get_settings",
        lambda: SimpleNamespace(agentcore_runtime_arn=arn, agentcore_region="us-east-1"),
    )
    monkeypatch.setattr(cloud, "_client", lambda region: client)


def test_only_classifies_and_transmits_bounded_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    client = Client(b'{"intent":"plan"}')
    setup_fake(monkeypatch, client)
    assert cloud.classify_read("查询一份供应商计划") == "plan"
    call = client.calls[0]
    assert json.loads(call["payload"]) == {"text": "查询一份供应商计划"}
    assert call["agentRuntimeArn"] == ARN
    assert len(call["runtimeSessionId"]) == 64
    assert "runtimeUserId" not in call
    assert client.stream.closed


@pytest.mark.parametrize(
    "body,status",
    [
        (b'{"intent":"submit"}', 200),
        (b'{"intent":"overview","text":"some other output"}', 200),
        (b'{"intent":null}', 200),
        (b'{"intent":"overview"}', 500),
        (b'{"intent":"approvals"}' + (b" " * 4096), 200),
        (b"not json", 200),
    ],
)
def test_rejects_response_outside_contract(
    monkeypatch: pytest.MonkeyPatch, body: bytes, status: int
) -> None:
    client = Client(body, status)
    setup_fake(monkeypatch, client)
    assert cloud.classify_read("查看一些信息") is None
    assert client.stream.closed


@pytest.mark.parametrize("arn", [None, "https://example.test", ARN.replace("east", "west")])
def test_does_not_use_aws_when_unconfigured_or_invalid(
    monkeypatch: pytest.MonkeyPatch, arn: str | None
) -> None:
    client = Client(b'{"intent":"overview"}')
    setup_fake(monkeypatch, client, arn)
    assert cloud.classify_read("查看一些信息") is None
    assert client.calls == []
