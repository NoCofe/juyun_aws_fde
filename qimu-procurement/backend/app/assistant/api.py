"""浏览器采购助手，使用当前会话权限。

QM_ASSISTANT_MODE=rules 时是一期规则版（云端模型只允许分类读意图）；Agent 模式下由后端签发
本轮 Agent 令牌并调用二期 Agent，每轮保存运行记录。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.assistant import agent_client, cloud, service
from app.assistant.schemas import ChatReply, ChatRequest, DraftTrace
from app.db.session import get_db
from app.identity.deps import current_user, session_token
from app.identity.service import AppUserView

router = APIRouter(prefix="/assistant", tags=["采购助手"])
Db = Annotated[Session, Depends(get_db)]
User = Annotated[AppUserView, Depends(current_user)]


@router.post("/chat")
def chat(body: ChatRequest, request: Request, response: Response, db: Db, user: User) -> ChatReply:
    answer = service.chat(
        db,
        user,
        body.message,
        body.context,
        session_key=session_token(request),
        classify=cloud.classify_read,
        session_id=body.session_id,
        invoke=agent_client.invoke_agent,
    )
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return answer


@router.get("/traces/{po_no}")
def get_trace(po_no: str, response: Response, db: Db, user: User) -> DraftTrace:
    response.headers["Cache-Control"] = "no-store"
    return service.get_trace(db, user, po_no)
