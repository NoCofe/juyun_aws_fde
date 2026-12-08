from unittest.mock import Mock

import pytest
import runtime
from botocore.exceptions import EndpointConnectionError
from fastapi.testclient import TestClient


def bedrock(monkeypatch, *, contents=None, exception=None):
    client = Mock()
    if contents is not None:
        client.converse.return_value = {"output": {"message": {"content": contents}}}
    if exception is not None:
        client.converse.side_effect = exception
    monkeypatch.setattr(runtime, "_bedrock", lambda: client)
    monkeypatch.delenv("QM_NOVA_MODEL_ID", raising=False)
    return client


def test_health_does_not_call_bedrock(monkeypatch):
    model = bedrock(monkeypatch)
    with TestClient(runtime.app) as client:
        assert client.get("/ping").json() == {"status": "Healthy"}
    model.converse.assert_not_called()


def test_classifies_using_nova_and_no_tools(monkeypatch):
    model = bedrock(monkeypatch, contents=[{"text": "overview"}])
    with TestClient(runtime.app) as client:
        response = client.post("/invocations", json={"text": "今天怎么补货"})
    assert response.status_code == 200
    assert response.json() == {"intent": "overview"}
    args = model.converse.call_args.kwargs
    assert args["modelId"] == "amazon.nova-lite-v1:0"
    assert args["messages"] == [{"role": "user", "content": [{"text": "今天怎么补货"}]}]
    assert "toolConfig" not in args


@pytest.mark.parametrize(
    "contents",
    [
        [{"text": "confirm"}],
        [{"text": "overview\nother"}],
        [{"toolUse": {"name": "approve"}}],
        [{"text": "orders"}, {"text": "notes"}],
    ],
)
def test_never_returns_a_write_or_free_text(monkeypatch, contents):
    bedrock(monkeypatch, contents=contents)
    with TestClient(runtime.app) as client:
        assert client.post("/invocations", json={"text": "提交"}).json() == {"intent": "unknown"}


def test_rejects_non_nova_configuration_and_extra_fields(monkeypatch):
    model = bedrock(monkeypatch)
    monkeypatch.setenv("QM_NOVA_MODEL_ID", "not-nova")
    with TestClient(runtime.app) as client:
        assert client.post("/invocations", json={"text": "看计划"}).json() == {"intent": "unknown"}
        assert (
            client.post("/invocations", json={"text": "看计划", "user_id": "B02"}).status_code
            == 422
        )
    model.converse.assert_not_called()


def test_model_failure_is_neutral(monkeypatch):
    bedrock(monkeypatch, exception=EndpointConnectionError(endpoint_url="https://stub.invalid"))
    with TestClient(runtime.app) as client:
        assert client.post("/invocations", json={"text": "看计划"}).json() == {"intent": "unknown"}
