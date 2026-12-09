"""把一期已登录会话缩减成短期、可撤销的 MCP 凭据。

两种受众：
- ``qimu:mcp:read``：IDE 等外部客户端，只读工具，经 ``POST /api/v1/mcp-token`` 签发。
- ``qimu:mcp:agent``：二期 Agent，只读工具加 ``create_draft``；只由后端在每轮对话开始时
  按当前会话签发（``issue_agent_token``），没有公开的 HTTP 签发接口。载荷里的
  ``may_draft`` 由后端按用户原话判定，Agent 和提示词改变不了它。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.datastructures import Headers

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.identity.deps import SESSION_COOKIE
from app.identity.models import AppUser, UserSession
from app.identity.security import hash_session_token
from app.identity.service import AppUserView, resolve_session

MCP_SCOPE = "qimu:mcp:read"
MCP_AGENT_SCOPE = "qimu:mcp:agent"
MCP_MAX_SECONDS = 3600
AGENT_MAX_SECONDS = 300
_AUDIENCES = frozenset({MCP_SCOPE, MCP_AGENT_SCOPE})
_MCP_ROLES = frozenset({"buyer", "manager"})
_TOKEN_PREFIX = "qm_mcp_v1"
_BEARER_CHALLENGE = 'Bearer realm="qimu-mcp"'
mcp_token_router = APIRouter(tags=["mcp"])


class McpToken(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    scope: str = MCP_SCOPE


@dataclass(frozen=True)
class McpPrincipal:
    """一次 MCP 请求的调用方：用户、令牌受众、本轮是否允许生成草稿。"""

    user: AppUserView
    audience: str
    may_draft: bool = False

    @property
    def is_agent(self) -> bool:
        return self.audience == MCP_AGENT_SCOPE


def read_bearer(headers: Headers) -> str:
    """不接受 Cookie、查询参数或多个 Authorization。"""
    values = headers.getlist("authorization")
    if len(values) != 1:
        return ""
    scheme, _, credential = values[0].partition(" ")
    if scheme.lower() != "bearer" or not credential or any(c.isspace() for c in credential):
        return ""
    return credential


def _signing_key() -> bytes | None:
    secret = get_settings().mcp_signing_key
    key = secret.get_secret_value().strip() if secret else ""
    return key.encode("utf-8") if len(key) >= 32 else None


def mcp_enabled() -> bool:
    return _signing_key() is not None


def _signature(key: bytes, payload: str) -> str:
    return hmac.new(key, f"{_TOKEN_PREFIX}.{payload}".encode("ascii"), hashlib.sha256).hexdigest()


def _encode(
    session: UserSession,
    expires: int,
    role: str,
    key: bytes,
    *,
    audience: str = MCP_SCOPE,
    may_draft: bool | None = None,
) -> str:
    claims: dict[str, Any] = {"sid": session.session_id, "exp": expires, "role": role}
    claims["aud"] = audience
    if may_draft is not None:
        claims["may_draft"] = may_draft
    raw = json.dumps(claims, separators=(",", ":")).encode("ascii")
    payload = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    return f"{_TOKEN_PREFIX}.{payload}.{_signature(key, payload)}"


def _claims(token: str) -> dict[str, Any] | None:
    key = _signing_key()
    if key is None or not 1 <= len(token) <= 512 or not token.isascii():
        return None
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != _TOKEN_PREFIX:
        return None
    payload, signature = parts[1:]
    if not hmac.compare_digest(signature, _signature(key, payload)):
        return None
    try:
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (binascii.Error, ValueError):
        return None
    if not isinstance(claims, dict) or claims.get("aud") not in _AUDIENCES:
        return None
    if claims["aud"] == MCP_AGENT_SCOPE and type(claims.get("may_draft")) is not bool:
        return None
    return claims


def resolve_mcp_session(db: Session, token: str) -> McpPrincipal | None:
    """每个 MCP 请求都重新校验：签名、受众、有效期、底层会话、账号状态和角色。"""
    claims = _claims(token)
    if claims is None:
        return None
    now = datetime.now(UTC)
    expiry = claims.get("exp")
    session_id = claims.get("sid")
    if type(expiry) is not int or expiry <= now.timestamp() or not isinstance(session_id, str):
        return None
    session = db.get(UserSession, session_id)
    if session is None or session.expires_at <= now:
        return None
    user = db.get(AppUser, session.user_id)
    if (
        user is None
        or not user.active
        or user.role not in _MCP_ROLES
        or user.role != claims.get("role")
    ):
        return None
    audience = str(claims["aud"])
    return McpPrincipal(
        user=AppUserView(user_id=user.user_id, name=user.name, role=user.role),
        audience=audience,
        may_draft=audience == MCP_AGENT_SCOPE and user.role == "buyer" and claims["may_draft"],
    )


def session_for_token(db: Session, original: str) -> UserSession | None:
    """一期会话令牌对应的有效会话行；过期或不存在时返回 None。"""
    if not original:
        return None
    session = db.scalar(
        select(UserSession).where(UserSession.token_hash == hash_session_token(original))
    )
    if session is None or session.expires_at <= datetime.now(UTC):
        return None
    return session


def issue_agent_token(db: Session, session: UserSession, may_draft: bool) -> str:
    """按当前登录会话签发本轮 Agent 令牌：5 分钟且不超过会话，载荷含 may_draft。"""
    key = _signing_key()
    if key is None:
        raise AppError(503, "MCP_DISABLED", "MCP 未配置")
    user = db.get(AppUser, session.user_id)
    if user is None or not user.active or user.role not in _MCP_ROLES:
        raise AppError(403, "FORBIDDEN", "此角色不能使用采购助手工具")
    now = int(datetime.now(UTC).timestamp())
    expiry = min(int(session.expires_at.timestamp()), now + AGENT_MAX_SECONDS)
    if expiry <= now:
        raise AppError(401, "UNAUTHENTICATED", "登录令牌即将过期，请重新登录")
    return _encode(
        session,
        expiry,
        user.role,
        key,
        audience=MCP_AGENT_SCOPE,
        may_draft=bool(may_draft and user.role == "buyer"),
    )


@mcp_token_router.post("/mcp-token")
def issue_token(
    request: Request, response: Response, db: Annotated[Session, Depends(get_db)]
) -> McpToken:
    """仅在此 REST 入口接受一期会话；客户端只取缩减权限的只读 MCP 凭据。"""
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    key = _signing_key()
    if key is None:
        raise AppError(503, "MCP_DISABLED", "MCP 未配置")
    original = (
        read_bearer(request.headers)
        if "authorization" in request.headers
        else request.cookies.get(SESSION_COOKIE, "")
    )
    user = resolve_session(db, original)
    if user is None:
        raise AppError(401, "UNAUTHENTICATED", "需要有效的采购系统登录令牌")
    if user.role not in _MCP_ROLES:
        raise AppError(403, "FORBIDDEN", "此角色不能签发 MCP 令牌")
    session = session_for_token(db, original)
    if session is None:
        raise AppError(401, "UNAUTHENTICATED", "需要有效的采购系统登录令牌")
    now = datetime.now(UTC)
    expiry = min(int(session.expires_at.timestamp()), int(now.timestamp()) + MCP_MAX_SECONDS)
    if expiry <= now.timestamp():
        raise AppError(401, "UNAUTHENTICATED", "登录令牌即将过期，请重新登录")
    return McpToken(
        access_token=_encode(session, expiry, user.role, key),
        expires_in=expiry - int(now.timestamp()),
    )


def bearer_challenge() -> dict[str, str]:
    return {"WWW-Authenticate": _BEARER_CHALLENGE}
