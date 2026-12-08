"""/auth/login、/auth/logout、/auth/me（契约 C4）。"""

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.identity.deps import SESSION_COOKIE, current_user, session_token
from app.identity.service import AppUserView, authenticate, create_session, end_session

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    user_id: str
    name: str
    role: str
    menus: list[str]

    @classmethod
    def of(cls, user: AppUserView) -> "UserOut":
        return cls(user_id=user.user_id, name=user.name, role=user.role, menus=user.menus)


class LoginResponse(BaseModel):
    token: str
    user: UserOut


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, response: Response, db: Session = Depends(get_db)) -> LoginResponse:
    user = authenticate(db, body.user_id, body.password)
    token = create_session(db, user)
    db.commit()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=get_settings().session_hours * 3600,
        path="/",
        httponly=True,
        samesite="lax",
    )
    return LoginResponse(token=token, user=UserOut.of(user))


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    _: AppUserView = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    token = session_token(request)
    if token:
        end_session(db, token)
        db.commit()
    response.status_code = 204
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")
    return response


@router.get("/me", response_model=UserOut)
def me(user: AppUserView = Depends(current_user)) -> UserOut:
    return UserOut.of(user)
