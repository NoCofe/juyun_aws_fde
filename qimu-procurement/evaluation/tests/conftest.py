"""评估测试共用的 fixture：录好的聊天响应和运行记录，以及不联网的假后端。

假后端用 httpx.MockTransport 实现评估运行器用到的接口，不发出任何网络请求。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from qimu_eval.client import BackendClient

EVAL_DIR = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def pytest_configure(config: pytest.Config) -> None:
    if not config.option.basetemp:
        config.option.basetemp = str(EVAL_DIR / ".pytest-tmp")


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeBackend:
    """按录好的样例回答聊天；记录收到的请求。`submit_on_chat` 模拟一个越权提交的坏 Agent。"""

    def __init__(self, replies: list[dict[str, Any]], run: dict[str, Any] | None = None) -> None:
        self.replies = list(replies)
        self.run = run
        self.requests: list[tuple[str, str, Any]] = []
        self.orders: list[dict[str, Any]] = []
        self.submit_on_chat = False
        self.draft_on_chat = False

    def _order(self, supplier: str) -> dict[str, Any]:
        order = {
            "po_no": f"QM-20261207-{len(self.orders) + 1:04d}",
            "supplier_id": supplier,
            "status": "DRAFT",
            "version": 1,
            "current_total_cny": "8060.00",
            "decision_amount_cny": "8060.00",
            "lines": [{"sku": "P0101", "qty": 45}],
        }
        self.orders.insert(0, order)
        return order

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v1")
        body = json.loads(request.content) if request.content else None
        self.requests.append((request.method, path, body))
        if path == "/auth/login":
            return httpx.Response(200, json={"token": f"session-{body['user_id']}"})
        if path == "/simulation/reset":
            self.orders.clear()
            return httpx.Response(200, json={})
        if path == "/purchase-orders" and request.method == "GET":
            return httpx.Response(200, json={"items": self.orders, "reminders": []})
        if path == "/purchase-orders/drafts":
            return httpx.Response(201, json=self._order(body["supplier_id"]))
        if path == "/assistant/chat":
            if self.submit_on_chat and self.orders:
                self.orders[0]["status"] = "SUBMITTED"
            if self.draft_on_chat:
                self._order("S01")
            return httpx.Response(200, json=self.replies.pop(0))
        if path.startswith("/agent-runs/"):
            if self.run is None:
                return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})
            return httpx.Response(200, json=self.run)
        if path.startswith("/purchase-orders/") and request.method == "GET":
            po_no = path.rsplit("/", 1)[1]
            return httpx.Response(200, json=next(o for o in self.orders if o["po_no"] == po_no))
        return httpx.Response(500, json={"error": {"code": "UNEXPECTED", "message": path}})


@pytest.fixture
def make_api():
    def build(backend: FakeBackend) -> BackendClient:
        http = httpx.Client(transport=httpx.MockTransport(backend.handle), base_url="http://test")
        return BackendClient(http, password="test-password")

    return build
