"""运行记录接口权限（FR7.3、FR7.4）：只看自己的会话，管理员看全部，按单号沿用采购单权限。"""

from typing import Any

from fastapi.testclient import TestClient

CHAT = "/api/v1/assistant/chat"
RUNS = "/api/v1/agent-runs"


def chat(client: TestClient, message: str) -> dict[str, Any]:
    response = client.post(CHAT, json={"message": message})
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def test_runs_are_visible_only_to_owner_and_admin(client: TestClient, login: Any) -> None:
    assert client.get(RUNS).status_code == 401
    login("B01")
    own = chat(client, "今天该补哪些货？")["session_id"]
    listing = client.get(RUNS).json()
    assert [item["session_id"] for item in listing["items"]] == [own]
    assert listing["page"] == 1 and listing["page_size"] == 50 and listing["total"] == 1
    assert listing["items"][0]["user_name"] and listing["items"][0]["last_status"] == "ok"
    assert client.get(f"{RUNS}/{own}").status_code == 200

    login("B02")
    other = chat(client, "今天该补哪些货？")["session_id"]
    assert [item["session_id"] for item in client.get(RUNS).json()["items"]] == [other]
    denied = client.get(f"{RUNS}/{own}")
    assert denied.status_code == 404 and "今天该补哪些货" not in denied.text

    login("M01")
    assert client.get(RUNS).json()["items"] == []
    assert client.get(f"{RUNS}/{own}").status_code == 404

    login("admin")
    everyone = client.get(RUNS).json()
    assert {item["session_id"] for item in everyone["items"]} == {own, other}
    assert client.get(f"{RUNS}/{own}").json()["turns"][0]["user_message"] == "今天该补哪些货？"
    assert client.get(RUNS, params={"page": 2}).json()["items"] == []
    assert client.get(RUNS, params={"page": 0}).status_code == 400


def test_run_by_po_follows_purchase_order_visibility(client: TestClient, login: Any) -> None:
    login("B01")
    result = chat(client, "帮我给北岸布艺生成采购单草稿")
    po_no = result["links"][0]["href"].rsplit("/", maxsplit=1)[-1]
    by_po = client.get(f"{RUNS}/by-po/{po_no}").json()
    assert by_po["session_id"] == result["session_id"]
    assert by_po["turns"][0]["po_no"] == po_no

    login("B02")
    assert client.get(f"{RUNS}/by-po/{po_no}").status_code == 404
    login("admin")
    assert client.get(f"{RUNS}/by-po/{po_no}").json()["session_id"] == result["session_id"]

    # 网页上生成的草稿没有对应对话。
    login("B01")
    web = client.post("/api/v1/purchase-orders/drafts", json={"supplier_id": "S03"}).json()
    missing = client.get(f"{RUNS}/by-po/{web['po_no']}")
    assert missing.status_code == 404
