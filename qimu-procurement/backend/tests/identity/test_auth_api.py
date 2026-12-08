"""登录、会话、退出（FR1.1、FR1.2、NFR1、C4）。"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.identity.models import UserSession
from app.identity.security import hash_session_token

ME = "/api/v1/auth/me"
Login = Callable[..., dict[str, object]]


def test_login_sets_cookie_and_returns_token(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login", json={"user_id": "B01", "password": "test-demo-password"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["user"] == {
        "user_id": "B01",
        "name": "林悦",
        "role": "buyer",
        "menus": ["replenishment", "my-orders"],
    }
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"qm_session={body['token']}")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie or "SameSite=Lax" in cookie
    assert "Path=/" in cookie
    # 用 Cookie 访问
    assert client.get(ME).json()["user_id"] == "B01"


def test_bearer_token_works_without_cookie(client: TestClient, login: Login) -> None:
    token = login("M01")["token"]
    client.cookies.clear()

    response = client.get(ME, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["menus"] == ["approvals", "audit"]


def test_token_is_stored_only_as_hash(client: TestClient, login: Login, db: Session) -> None:
    token = str(login("admin")["token"])
    stored = db.scalars(select(UserSession.token_hash)).all()
    assert stored == [hash_session_token(token)]
    assert token not in stored


def test_wrong_password_is_401(client: TestClient) -> None:
    response = client.post("/api/v1/auth/login", json={"user_id": "B01", "password": "wrong"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
    assert "set-cookie" not in response.headers


def test_not_logged_in_is_401(client: TestClient) -> None:
    response = client.get(ME)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
    assert client.get(ME, headers={"Authorization": "Bearer not-a-token"}).status_code == 401


def test_logout_invalidates_session(client: TestClient, login: Login) -> None:
    token = login("B02")["token"]

    response = client.post("/api/v1/auth/logout", headers={"Content-Type": "application/json"})
    assert response.status_code == 204

    client.cookies.clear()
    assert client.get(ME, headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_session_survives_reset_initial_data(client: TestClient, login: Login, db: Session) -> None:
    from app.seed.loader import reset_initial_data

    login("admin")
    reset_initial_data(db)

    assert client.get(ME).json()["user_id"] == "admin"


def test_expired_session_is_401(client: TestClient, login: Login, db: Session) -> None:
    login("B01")
    session = db.scalars(select(UserSession)).one()
    session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()

    assert client.get(ME).status_code == 401
