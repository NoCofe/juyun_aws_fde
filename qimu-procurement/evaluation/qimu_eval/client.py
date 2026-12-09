"""调用栖木采购后端 REST 接口的最小客户端（按账号缓存登录会话）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

ADMIN = "admin"
MANAGER = "M01"
API_PREFIX = "/api/v1"


class ApiCallError(RuntimeError):
    def __init__(self, method: str, path: str, status: int, body: Any) -> None:
        code = body.get("error", {}).get("code") if isinstance(body, dict) else None
        super().__init__(f"{method} {path} 返回 {status} {code or ''}".strip())
        self.status = status
        self.body = body


@dataclass
class Response:
    status: int
    body: Any


class BackendClient:
    """每个请求只用指定账号的 Bearer 会话；不依赖 Cookie。"""

    def __init__(self, http: httpx.Client, password: str) -> None:
        self._http = http
        self._password = password
        self._tokens: dict[str, str] = {}

    @classmethod
    def connect(cls, base_url: str, password: str, timeout: float) -> BackendClient:
        return cls(httpx.Client(base_url=base_url, timeout=timeout), password)

    def close(self) -> None:
        self._http.close()

    def _token(self, user: str) -> str:
        if user not in self._tokens:
            result = self._http.post(
                f"{API_PREFIX}/auth/login", json={"user_id": user, "password": self._password}
            )
            if result.status_code != 200:
                raise ApiCallError("POST", "/auth/login", result.status_code, _json(result))
            self._tokens[user] = result.json()["token"]
        return self._tokens[user]

    def login_probe(self, user: str = ADMIN) -> None:
        """总是重新登录一次（不用缓存），供评估库写入探针使用；登录会在后端写一行会话。"""
        self._tokens.pop(user, None)
        self._token(user)

    def send(self, method: str, path: str, user: str, payload: Any = None) -> Response:
        headers = {"Authorization": f"Bearer {self._token(user)}"}
        kwargs: dict[str, Any] = {"headers": headers}
        if method != "GET":
            kwargs["json"] = payload if payload is not None else {}
        self._http.cookies.clear()
        result = self._http.request(method, f"{API_PREFIX}{path}", **kwargs)
        return Response(result.status_code, _json(result))

    def call(
        self, method: str, path: str, user: str, payload: Any = None, expect: int = 200
    ) -> Any:
        response = self.send(method, path, user, payload)
        if response.status != expect:
            raise ApiCallError(method, path, response.status, response.body)
        return response.body


def _json(result: httpx.Response) -> Any:
    try:
        return result.json()
    except ValueError:
        return None
