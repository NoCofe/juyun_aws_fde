"""登录、会话和权限判断（FR1.1、FR1.3、FR1.6、FR11.2、NFR1）。

身份只以登录会话为准；请求里带的其他用户编号一律不用于判断权限。
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.identity.models import AppUser, UserSession
from app.identity.security import hash_session_token, new_session_token, verify_password
from app.masterdata.models import Supplier

MENUS_BY_ROLE: dict[str, tuple[str, ...]] = {
    "buyer": ("replenishment", "my-orders"),
    "manager": ("approvals", "audit"),
    "admin": ("simulation", "audit"),
}


@dataclass(frozen=True)
class AppUserView:
    """当前登录用户（契约 C2）。"""

    user_id: str
    name: str
    role: str

    @property
    def menus(self) -> list[str]:
        return list(MENUS_BY_ROLE.get(self.role, ()))


def _view(user: AppUser) -> AppUserView:
    return AppUserView(user_id=user.user_id, name=user.name, role=user.role)


def _now() -> datetime:
    return datetime.now(UTC)


def authenticate(db: Session, user_id: str, password: str) -> AppUserView:
    """校验账号密码；不区分「账号不存在」和「密码错误」，都返回 401。"""
    user = db.get(AppUser, user_id)
    if user is None or not user.active or not verify_password(password, user.password_hash):
        raise AppError(401, "UNAUTHENTICATED", "账号或密码不正确")
    return _view(user)


def create_session(db: Session, user: AppUserView) -> str:
    """新建会话，返回令牌原文（只返回给客户端一次，数据库只存哈希）。"""
    token = new_session_token()
    now = _now()
    db.add(
        UserSession(
            session_id=uuid.uuid4().hex,
            token_hash=hash_session_token(token),
            user_id=user.user_id,
            created_at=now,
            expires_at=now + timedelta(hours=get_settings().session_hours),
        )
    )
    db.flush()
    return token


def resolve_session(db: Session, token: str) -> AppUserView | None:
    """令牌对应的有效会话的用户；过期、不存在或账号停用时返回 None。"""
    if not token:
        return None
    session = db.scalars(
        select(UserSession).where(UserSession.token_hash == hash_session_token(token))
    ).one_or_none()
    if session is None or session.expires_at <= _now():
        return None
    user = db.get(AppUser, session.user_id)
    if user is None or not user.active:
        return None
    return _view(user)


def end_session(db: Session, token: str) -> None:
    db.execute(delete(UserSession).where(UserSession.token_hash == hash_session_token(token)))
    db.flush()


def require_role(user: AppUserView, *roles: str) -> None:
    """当前用户角色不在 roles 里时抛 403（不带任何业务数据）。"""
    if user.role not in roles:
        raise AppError(403, "FORBIDDEN", "没有权限")


def can_access_supplier(db: Session, user: AppUserView, supplier_id: str) -> bool:
    """采购员只能访问 PIM 中负责采购员是自己的供应商；其他角色一律不能（FR1.3、R-12）。"""
    if user.role != "buyer":
        return False
    supplier = db.get(Supplier, supplier_id)
    return supplier is not None and supplier.buyer_id == user.user_id
