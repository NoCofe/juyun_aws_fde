"""单元测试不读取 AWS 凭据、不发出网络请求：清掉 AWS 环境变量，禁止建立网络连接。"""

from __future__ import annotations

import socket

import pytest


@pytest.fixture(autouse=True)
def _no_aws_no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("AWS_PROFILE", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AWS_CONFIG_FILE", "/nonexistent")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "/nonexistent")

    def _blocked(*_args: object, **_kwargs: object) -> None:
        raise OSError("network is disabled in unit tests")

    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
