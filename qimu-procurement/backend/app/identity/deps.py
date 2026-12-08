"""FastAPI 依赖：from app.identity.deps import current_user。"""

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import get_db
from app.identity.service import AppUserView, resolve_session

SESSION_COOKIE = "qm_session"


def session_token(request: Request) -> str | None:
    """取会话令牌：先看 Authorization: Bearer，再看 Cookie qm_session。"""
    authorization = request.headers.get("authorization", "")
    scheme, _, credentials = authorization.partition(" ")
    if scheme.lower() == "bearer" and credentials.strip():
        return credentials.strip()
    return request.cookies.get(SESSION_COOKIE) or None


def current_user(request: Request, db: Session = Depends(get_db)) -> AppUserView:
    """当前登录用户；没有有效会话时抛 401。"""
    token = session_token(request)
    user = resolve_session(db, token) if token else None
    if user is None:
        raise AppError(401, "UNAUTHENTICATED", "未登录或会话已过期，请重新登录")
    return user
