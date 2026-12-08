"""通过真实 HTTP 路由使用每个测试独有的初始 SQLite 数据库。"""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from tests.conftest import TEST_PASSWORD

BUYER = "B01"
OTHER_BUYER = "B02"
MANAGER = "M01"
ADMIN = "admin"


class ProcurementHttp:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.tokens: dict[str, str] = {}

    def request(
        self,
        method: str,
        path: str,
        *,
        user: str | None = BUYER,
        expected_status: int = 200,
        payload: dict[str, Any] | None = None,
        content_type: str | None = "application/json",
    ) -> Response:
        headers = {"Content-Type": content_type} if content_type else {}
        if user is not None:
            if user not in self.tokens:
                result = self.client.post(
                    "/api/v1/auth/login", json={"user_id": user, "password": TEST_PASSWORD}
                )
                assert result.status_code == 200, result.text
                self.tokens[user] = result.json()["token"]
            headers["Authorization"] = f"Bearer {self.tokens[user]}"
        # 不依赖登录写入的 Cookie；每个请求只以其指定身份调用。
        self.client.cookies.clear()
        result = self.client.request(method, f"/api/v1{path}", json=payload, headers=headers)
        assert result.status_code == expected_status, result.text
        return result

    def result(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        value = self.request(method, path, **kwargs).json()
        assert isinstance(value, dict), value
        return value

    def overview(self, *, user: str = BUYER) -> dict[str, Any]:
        return self.result("GET", "/replenishment/overview", user=user)

    def plan(self, supplier: str, *, user: str = BUYER) -> dict[str, Any]:
        return self.result("GET", f"/replenishment/suppliers/{supplier}/plan", user=user)

    def create(self, supplier: str, *, user: str = BUYER) -> dict[str, Any]:
        return self.result(
            "POST",
            "/purchase-orders/drafts",
            payload={"supplier_id": supplier},
            user=user,
            expected_status=201,
        )

    def order(self, po_no: str, *, user: str = BUYER) -> dict[str, Any]:
        return self.result("GET", f"/purchase-orders/{po_no}", user=user)

    def confirm(self, draft: dict[str, Any]) -> dict[str, Any]:
        return self.result(
            "POST",
            f"/purchase-orders/{draft['po_no']}/confirm",
            payload={"version": draft["version"]},
        )

    def sync(self, value: str = "2026-12-08T06:00:00+08:00") -> dict[str, Any]:
        return self.result("POST", "/simulation/sync", user=ADMIN, payload={"synced_at": value})

    def import_wms(self, order: dict[str, Any], line: dict[str, Any]) -> dict[str, Any]:
        return self.result(
            "POST",
            "/simulation/wms-po-lines",
            user=ADMIN,
            expected_status=201,
            payload={"source_ref": order["po_no"], "sku": line["sku"], "qty": line["qty"]},
        )


@pytest.fixture
def api(client: TestClient) -> ProcurementHttp:
    return ProcurementHttp(client)
