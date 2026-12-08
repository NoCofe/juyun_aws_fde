"""统一错误格式和只接受 JSON 请求体（契约第 2 节、第 6 节补充规则）。"""

from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.core.errors import AppError, install_error_handling


def _error_keys(body: dict[str, dict[str, object]]) -> set[str]:
    return set(body["error"])


def test_non_json_write_request_is_400(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        content="user_id=B01&password=test-demo-password",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "BAD_REQUEST"
    assert "set-cookie" not in response.headers


def test_validation_error_is_400_in_error_format(client: TestClient) -> None:
    response = client.post("/api/v1/auth/login", json={"user_id": "B01"})
    assert response.status_code == 400
    body = response.json()
    assert _error_keys(body) == {"code", "message", "details"}
    assert body["error"]["code"] == "BAD_REQUEST"
    assert body["error"]["details"]["errors"][0]["loc"] == ["body", "password"]


def test_unknown_route_is_404_in_error_format(client: TestClient) -> None:
    response = client.get("/api/v1/nothing-here")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_app_error_is_rendered_with_details() -> None:
    app = FastAPI()
    install_error_handling(app)
    router = APIRouter()

    @router.get("/boom")
    def boom() -> None:
        raise AppError(422, "BELOW_MOA", "低于起订额", {"max_reducible_cny": "60.00"})

    app.include_router(router)
    response = TestClient(app).get("/boom")

    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "BELOW_MOA",
            "message": "低于起订额",
            "details": {"max_reducible_cny": "60.00"},
        }
    }


def test_bodyless_writes_require_json_before_handler_runs() -> None:
    app = FastAPI()
    install_error_handling(app)
    writes: list[str] = []

    @app.api_route("/write", methods=["POST", "PUT", "PATCH", "DELETE"])
    def write() -> dict[str, bool]:
        writes.append("written")
        return {"ok": True}

    with TestClient(app) as client:
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            for headers in ({}, {"Content-Type": "text/plain"}):
                response = client.request(method, "/write", headers=headers)
                assert response.status_code == 400
                assert response.json()["error"]["code"] == "BAD_REQUEST"
        assert writes == []
        result = client.post("/write", headers={"Content-Type": "application/json; charset=UTF-8"})
        assert result.status_code == 200
        assert writes == ["written"]
