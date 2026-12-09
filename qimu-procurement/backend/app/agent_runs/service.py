"""运行记录：保存每轮对话的会话、轮次、步骤，并按权限查询（FR7.2–FR7.4、FR3.3）。

服务函数只 flush，由接口处理函数提交。摘要截断到 500 字并去掉令牌。
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent_runs.entities import TurnEntities, summary_text
from app.agent_runs.models import AgentSession, AgentStep, AgentTurn
from app.assistant.agent_client import AgentStepResult
from app.core.errors import AppError
from app.identity.models import AppUser
from app.identity.service import AppUserView

SUMMARY_LIMIT = 500
FACTS_LIMIT = 16000
HISTORY_TURNS = 10
PAGE_SIZE = 50
_TOKEN = re.compile(r"qm_mcp_v1\.[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)?")
_REDACTED = "[已隐去令牌]"
_NOT_FOUND = "没有找到这个会话，或你没有权限查看"


@dataclass
class TurnRecord:
    """一轮对话要保存的内容。"""

    message: str
    reply: str
    may_draft: bool
    status: str
    duration_ms: int
    started_at: datetime
    steps: Sequence[AgentStepResult] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    trace_id: str | None = None
    po_no: str | None = None
    error: str | None = None
    entities: TurnEntities = field(default_factory=TurnEntities)


@dataclass(frozen=True)
class RunSettings:
    mode: str
    prompt_version: str
    model_id: str


def redact(text: str | None, secret: str | None = None) -> str:
    """去掉令牌：本轮令牌原文和任何 MCP 令牌格式的字符串。"""
    value = text or ""
    if secret:
        value = value.replace(secret, _REDACTED)
    return _TOKEN.sub(_REDACTED, value)


def scrub(text: str | None, secret: str | None = None) -> str:
    """去掉令牌后截断到 500 字（步骤摘要、错误说明）。"""
    return redact(text, secret)[:SUMMARY_LIMIT]


def _facts_text(facts: dict[str, Any] | None, secret: str | None) -> str | None:
    """工具事实存成 JSON 文本；超长时只留工具名并标明已截断，任何情况下都去掉令牌。"""
    if facts is None:
        return None
    text = redact(json.dumps(facts, ensure_ascii=False, default=str), secret)
    if len(text) > FACTS_LIMIT:
        text = json.dumps({"tool": facts.get("tool"), "truncated": True}, ensure_ascii=False)
    return text


def _facts_object(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def find_own_session(db: Session, user: AppUserView, session_id: str | None) -> AgentSession | None:
    """续接本人会话；编号不存在时返回 None（开新会话），属于别人时按不存在处理（404）。"""
    if session_id is None:
        return None
    row = db.get(AgentSession, session_id)
    if row is None:
        return None
    if row.user_id != user.user_id:
        raise AppError(404, "NOT_FOUND", _NOT_FOUND)
    return row


def history(db: Session, session: AgentSession | None) -> list[dict[str, str]]:
    """最近 10 轮成功对话，按时间顺序展开成 user / assistant 消息。

    该轮有工具结果实体时，附在助手消息后（「上一轮工具结果要点」）；契约仍是 role 和 content。
    """
    if session is None:
        return []
    turns = db.scalars(
        select(AgentTurn)
        .where(AgentTurn.session_id == session.session_id, AgentTurn.status != "error")
        .order_by(AgentTurn.turn_no.desc())
        .limit(HISTORY_TURNS)
    ).all()
    messages: list[dict[str, str]] = []
    for turn in reversed(turns):
        points = summary_text(TurnEntities.from_json(turn.tool_entities))
        content = f"{turn.reply}\n\n{points}" if points else turn.reply
        messages.append({"role": "user", "content": turn.user_message})
        messages.append({"role": "assistant", "content": content})
    return messages


def last_entities(db: Session, session: AgentSession | None) -> TurnEntities:
    """上一轮（不含出错的轮次）工具结果里的关键实体，含该轮生成的草稿单号。"""
    if session is None:
        return TurnEntities()
    turn = db.scalars(
        select(AgentTurn)
        .where(AgentTurn.session_id == session.session_id, AgentTurn.status != "error")
        .order_by(AgentTurn.turn_no.desc())
        .limit(1)
    ).first()
    if turn is None:
        return TurnEntities()
    entities = TurnEntities.from_json(turn.tool_entities)
    if turn.po_no and turn.po_no not in entities.po_nos:
        entities.po_nos.insert(0, turn.po_no)
    return entities


def last_exchange(db: Session, session: AgentSession | None) -> tuple[str, str] | None:
    """上一轮（不含出错的轮次）用户的原话和最终回答，供「生成草稿」这类指代确定所指供应商。"""
    if session is None:
        return None
    turn = db.scalars(
        select(AgentTurn)
        .where(AgentTurn.session_id == session.session_id, AgentTurn.status != "error")
        .order_by(AgentTurn.turn_no.desc())
        .limit(1)
    ).first()
    return (turn.user_message, turn.reply) if turn is not None else None


def session_order_numbers(db: Session, session: AgentSession | None) -> set[str]:
    """本会话此前各轮工具结果里出现过的单号（含各轮生成的草稿），供回答核对使用。"""
    if session is None:
        return set()
    rows = db.execute(
        select(AgentTurn.tool_entities, AgentTurn.po_no).where(
            AgentTurn.session_id == session.session_id
        )
    ).all()
    numbers: set[str] = set()
    for raw, po_no in rows:
        numbers.update(TurnEntities.from_json(raw).po_nos)
        if po_no:
            numbers.add(po_no)
    return numbers


def record_turn(
    db: Session,
    user: AppUserView,
    session: AgentSession | None,
    run: RunSettings,
    record: TurnRecord,
    *,
    secret: str | None = None,
    new_session_id: str | None = None,
) -> tuple[AgentSession, AgentTurn]:
    """保存一轮对话；session 为 None 时开新会话（编号用 new_session_id 或新 UUID）。"""
    now = datetime.now(UTC)
    if session is None:
        session = AgentSession(
            session_id=new_session_id or str(uuid.uuid4()),
            user_id=user.user_id,
            user_role=user.role,
            mode=run.mode,
            prompt_version=run.prompt_version,
            model_id=run.model_id,
            started_at=record.started_at,
            last_active_at=now,
            turn_count=0,
            total_input_tokens=0,
            total_output_tokens=0,
        )
        db.add(session)
        db.flush()
    session.turn_count += 1
    session.last_active_at = now
    session.total_input_tokens += record.input_tokens
    session.total_output_tokens += record.output_tokens
    turn = AgentTurn(
        turn_id=str(uuid.uuid4()),
        session_id=session.session_id,
        turn_no=session.turn_count,
        user_message=record.message,
        reply=redact(record.reply, secret),
        may_draft=record.may_draft,
        po_no=record.po_no,
        trace_id=record.trace_id,
        status=record.status,
        error=scrub(record.error, secret) if record.error else None,
        duration_ms=record.duration_ms,
        input_tokens=record.input_tokens,
        output_tokens=record.output_tokens,
        created_at=record.started_at,
        tool_entities=record.entities.to_json(),
    )
    db.add(turn)
    db.flush()
    db.add_all(
        AgentStep(
            step_id=str(uuid.uuid4()),
            turn_id=turn.turn_id,
            seq=seq,
            step_type=step.type,
            name=step.name[:128],
            input_summary=scrub(step.input_summary, secret),
            output_summary=scrub(step.output_summary, secret),
            started_at=step.started_at,
            duration_ms=step.duration_ms,
            input_tokens=step.input_tokens,
            output_tokens=step.output_tokens,
            error=scrub(step.error, secret) if step.error else None,
            caller=step.caller,
            facts=_facts_text(step.facts, secret),
        )
        for seq, step in enumerate(record.steps, start=1)
    )
    db.flush()
    return session, turn


def _summary(db: Session, session: AgentSession, user_name: str | None) -> dict[str, Any]:
    last_status = db.scalar(
        select(AgentTurn.status)
        .where(AgentTurn.session_id == session.session_id)
        .order_by(AgentTurn.turn_no.desc())
        .limit(1)
    )
    return {
        "session_id": session.session_id,
        "user_id": session.user_id,
        "user_name": user_name,
        "user_role": session.user_role,
        "mode": session.mode,
        "prompt_version": session.prompt_version,
        "model_id": session.model_id,
        "started_at": session.started_at,
        "last_active_at": session.last_active_at,
        "turn_count": session.turn_count,
        "total_input_tokens": session.total_input_tokens,
        "total_output_tokens": session.total_output_tokens,
        "last_status": last_status,
    }


def list_sessions(db: Session, user: AppUserView, page: int) -> dict[str, Any]:
    """管理员看全部；经理和采购员只看自己的会话。每页 50 条，最近活跃的在前。"""
    query = select(AgentSession, AppUser.name).join(
        AppUser, AppUser.user_id == AgentSession.user_id
    )
    count = select(func.count()).select_from(AgentSession)
    if user.role != "admin":
        query = query.where(AgentSession.user_id == user.user_id)
        count = count.where(AgentSession.user_id == user.user_id)
    rows = db.execute(
        query.order_by(AgentSession.last_active_at.desc(), AgentSession.session_id)
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    ).all()
    return {
        "items": [_summary(db, session, name) for session, name in rows],
        "page": page,
        "page_size": PAGE_SIZE,
        "total": db.scalar(count) or 0,
    }


def visible_session(db: Session, user: AppUserView, session_id: str) -> AgentSession:
    session = db.get(AgentSession, session_id)
    if session is None or (user.role != "admin" and session.user_id != user.user_id):
        raise AppError(404, "NOT_FOUND", _NOT_FOUND)
    return session


def session_for_po(db: Session, po_no: str) -> AgentSession:
    """草稿对应的会话；调用方先按采购单可见权限检查。"""
    turn = db.scalars(
        select(AgentTurn).where(AgentTurn.po_no == po_no).order_by(AgentTurn.created_at.desc())
    ).first()
    session = db.get(AgentSession, turn.session_id) if turn else None
    if session is None:
        raise AppError(404, "NOT_FOUND", "这张采购单不是由采购助手对话生成的")
    return session


def session_detail(db: Session, session: AgentSession) -> dict[str, Any]:
    user = db.get(AppUser, session.user_id)
    turns = db.scalars(
        select(AgentTurn)
        .where(AgentTurn.session_id == session.session_id)
        .order_by(AgentTurn.turn_no)
    ).all()
    steps = db.scalars(
        select(AgentStep)
        .where(AgentStep.turn_id.in_([turn.turn_id for turn in turns]))
        .order_by(AgentStep.seq)
    ).all()
    by_turn: dict[str, list[AgentStep]] = {}
    for step in steps:
        by_turn.setdefault(step.turn_id, []).append(step)
    return {
        **_summary(db, session, user.name if user else None),
        "turns": [
            {
                "turn_id": turn.turn_id,
                "turn_no": turn.turn_no,
                "user_message": turn.user_message,
                "reply": turn.reply,
                "may_draft": turn.may_draft,
                "po_no": turn.po_no,
                "trace_id": turn.trace_id,
                "status": turn.status,
                "error": turn.error,
                "duration_ms": turn.duration_ms,
                "input_tokens": turn.input_tokens,
                "output_tokens": turn.output_tokens,
                "created_at": turn.created_at,
                "steps": [
                    {
                        "step_id": step.step_id,
                        "seq": step.seq,
                        "type": step.step_type,
                        "name": step.name,
                        "input_summary": step.input_summary,
                        "output_summary": step.output_summary,
                        "started_at": step.started_at,
                        "duration_ms": step.duration_ms,
                        "input_tokens": step.input_tokens,
                        "output_tokens": step.output_tokens,
                        "error": step.error,
                        "caller": step.caller or "model",
                        "facts": _facts_object(step.facts),
                    }
                    for step in by_turn.get(turn.turn_id, [])
                ],
            }
            for turn in turns
        ],
    }
