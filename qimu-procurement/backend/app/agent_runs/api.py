"""运行记录接口（FR7.3、FR7.4）：管理员看全部，经理和采购员看自己的会话。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.agent_runs import service
from app.agent_runs.schemas import SessionDetail, SessionList
from app.assistant import service as assistant
from app.db.session import get_db
from app.identity.deps import current_user
from app.identity.service import AppUserView

router = APIRouter(prefix="/agent-runs", tags=["运行记录"])
Db = Annotated[Session, Depends(get_db)]
User = Annotated[AppUserView, Depends(current_user)]


@router.get("")
def list_runs(
    response: Response, db: Db, user: User, page: Annotated[int, Query(ge=1, le=10000)] = 1
) -> SessionList:
    response.headers["Cache-Control"] = "no-store"
    return SessionList.model_validate(service.list_sessions(db, user, page))


@router.get("/by-po/{po_no}")
def run_by_po(po_no: str, response: Response, db: Db, user: User) -> SessionDetail:
    """草稿对应的对话；沿用采购单可见权限（看不到采购单就看不到对话）。"""
    response.headers["Cache-Control"] = "no-store"
    assistant.get_trace(db, user, po_no)
    return SessionDetail.model_validate(
        service.session_detail(db, service.session_for_po(db, po_no))
    )


@router.get("/{session_id}")
def run_detail(session_id: str, response: Response, db: Db, user: User) -> SessionDetail:
    response.headers["Cache-Control"] = "no-store"
    return SessionDetail.model_validate(
        service.session_detail(db, service.visible_session(db, user, session_id))
    )
