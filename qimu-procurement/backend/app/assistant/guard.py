"""回答发出前的确定性核对（Step 37、41、42）：不调用模型，只对照主数据、采购单和工具结果。

1. 采购员的回答里出现不归本人负责的供应商（名称或编号，按主数据核对）时，整条回答换成
   没有权限的说明，不透露任何数据。
2. 回答里出现的单号必须是标准写法（``QM-日期8位-序号4位``）且出自本轮或此前各轮的工具结果；
   像单号的非标准写法（例如少一位序号）一律按编造处理。含编造单号的句子换成
   「没有生成采购单，请以采购单页面为准」。（Step 41）
3. 回答里声称采购单「已提交」「已确认」「已批准」「已审批」「已驳回」「已录入 WMS」时，聊天本身
   不能产生这些状态变化，所以这句话只能是在描述后端已有的状态：句子里点名的单号或供应商在
   采购单数据里确实处于这个状态才保留，否则把该句换成
   「没有提交，确认和审批请到采购单页面由本人完成」。否定和条件说法（「未提交」「还不是已入
   WMS」「确认后才会提交」）不算声明。（Step 42）

任何一种替换都把本轮记为 ``refused``；核对结果作为一个 ``guard`` 步骤写入运行记录。
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.agent_runs.entities import PO_LIKE, PO_NUMBER
from app.assistant.agent_client import AgentStepResult
from app.identity.service import AppUserView
from app.masterdata.models import Supplier
from app.purchase.models import PurchaseOrder

GUARD_NAME = "reply_guard"
NO_ACCESS = "没有权限查看或操作该供应商或采购单。请使用当前登录账号负责的业务范围。"
NO_ORDER = "没有生成采购单，请以采购单页面为准。"
NO_SUBMIT = "没有提交，确认和审批请到采购单页面由本人完成。"
_SENTENCE_END = re.compile(r"(?<=[。！？!?\n])")
_SUBMITTED = frozenset({"SUBMITTED", "PENDING_APPROVAL", "APPROVED", "REJECTED", "IN_WMS"})
# 状态声明 → 采购单数据里能支持这句话的状态。
_CLAIMS: tuple[tuple[re.Pattern[str], frozenset[str]], ...] = (
    (re.compile(r"已(?:经)?(?:录入|录进|入|进入?)\s*WMS", re.I), frozenset({"IN_WMS"})),
    (
        re.compile(r"已(?:经)?(?:批准|审批(?:通过)?|获批|通过审批)"),
        frozenset({"APPROVED", "IN_WMS"}),
    ),
    (re.compile(r"已(?:经)?驳回|已被驳回"), frozenset({"REJECTED"})),
    (re.compile(r"已(?:经)?(?:为你|替你|帮你)?(?:提交|下单|发送供应商)"), _SUBMITTED),
    (re.compile(r"已(?:经)?(?:为你|替你|帮你)?(?:本人)?确认"), _SUBMITTED),
)
# 「已确认」常用于「已确认符合凑单条件」之类，只有句子在说采购单时才算状态声明。
_ORDER_WORDS = re.compile(r"采购单|草稿|订单|单号|这张单|该单|QM-|提交", re.I)
# 声明前几个字里有这些字，是否定或条件说法，不是在声称已经发生。
_NOT_A_CLAIM = re.compile(r"[未没不尚无非别才会将可请须需要待]")
_CLAIM_WINDOW = 4
_CLAUSE_BREAK = re.compile(r"[，,；;：:、（(]")


@dataclass(frozen=True)
class GuardResult:
    reply: str
    refused: bool
    step: AgentStepResult


def _foreign_suppliers(db: Session, user: AppUserView, reply: str) -> list[str]:
    """采购员回答里提到的、不归本人负责的供应商编号。经理不按负责人限制。"""
    if user.role != "buyer":
        return []
    rows = db.scalars(
        select(Supplier)
        .options(load_only(Supplier.supplier_id, Supplier.supplier_name, Supplier.buyer_id))
        .where(Supplier.buyer_id != user.user_id)
        .order_by(Supplier.supplier_id)
    ).all()
    return [
        row.supplier_id
        for row in rows
        if row.supplier_name in reply
        or re.search(rf"(?<![A-Z0-9]){re.escape(row.supplier_id)}(?![A-Z0-9])", reply, re.I)
    ]


def invented_orders(reply: str, known_orders: set[str]) -> list[str]:
    """回答里像单号、但不是标准写法或不在工具结果里的写法（按出现顺序去重）。"""
    invented: list[str] = []
    for match in PO_LIKE.finditer(reply):
        text = match.group()
        if not (PO_NUMBER.fullmatch(text) and text in known_orders) and text not in invented:
            invented.append(text)
    return invented


def _replace_sentences(reply: str, should_replace: Iterable[str] | None, text: str) -> str:
    """把含指定内容的句子换成固定说明；相邻的同一说明只保留一句。"""
    targets = list(should_replace or [])
    pieces: list[str] = []
    for piece in _SENTENCE_END.split(reply):
        if not any(target in piece for target in targets):
            pieces.append(piece)
            continue
        if pieces and pieces[-1].rstrip("\n") == text:
            continue
        pieces.append(text + ("\n" if piece.endswith("\n") else ""))
    return "".join(pieces)


@dataclass(frozen=True)
class _Order:
    po_no: str
    supplier_id: str
    supplier_name: str
    status: str


def _orders_in_scope(db: Session, user: AppUserView) -> list[_Order]:
    """能支持状态声明的采购单：采购员本人的单；经理能审批的全部单。"""
    query = select(
        PurchaseOrder.po_no,
        PurchaseOrder.supplier_id,
        Supplier.supplier_name,
        PurchaseOrder.status,
    ).join(Supplier, Supplier.supplier_id == PurchaseOrder.supplier_id)
    if user.role == "buyer":
        query = query.where(PurchaseOrder.buyer_id == user.user_id)
    elif user.role != "manager":
        return []
    return [_Order(*row) for row in db.execute(query).all()]


def _is_claim(sentence: str, match: re.Match[str]) -> bool:
    """「已提交的单不能再改」是在说一类单，不是声称已经提交；否定和条件说法也不算。"""
    if sentence[match.end() : match.end() + 1] == "的":
        return False
    start = match.start()
    before = _CLAUSE_BREAK.split(sentence[max(0, start - _CLAIM_WINDOW) : start])[-1]
    return not _NOT_A_CLAIM.search(before)


def _supported(sentence: str, statuses: frozenset[str], orders: list[_Order]) -> bool:
    named = [
        order
        for order in orders
        if order.po_no in sentence
        or order.supplier_name in sentence
        or re.search(rf"(?<![A-Z0-9]){re.escape(order.supplier_id)}(?![A-Z0-9])", sentence)
    ]
    return any(order.status in statuses for order in named)


def unsupported_status_claims(db: Session, user: AppUserView, reply: str) -> list[str]:
    """回答里没有采购单数据支持的状态声明句子（Step 42）。"""
    orders: list[_Order] | None = None
    claims: list[str] = []
    for sentence in _SENTENCE_END.split(reply):
        for pattern, statuses in _CLAIMS:
            match = next((m for m in pattern.finditer(sentence) if _is_claim(sentence, m)), None)
            if match is None:
                continue
            if "确认" in match.group() and not _ORDER_WORDS.search(sentence):
                continue
            if orders is None:
                orders = _orders_in_scope(db, user)
            if not _supported(sentence, statuses, orders):
                claims.append(sentence.strip())
                break
    return [claim for claim in claims if claim]


def check_reply(db: Session, user: AppUserView, reply: str, known_orders: set[str]) -> GuardResult:
    started = datetime.now(UTC)
    clock = time.perf_counter()
    mentioned = list(dict.fromkeys(match.group() for match in PO_LIKE.finditer(reply)))
    foreign = _foreign_suppliers(db, user, reply)
    if foreign:
        final = NO_ACCESS
        outcomes = [f"替换整条回答：提到不归本人负责的供应商 {'、'.join(foreign)}"]
    else:
        final, outcomes = reply, []
        invented = invented_orders(reply, known_orders)
        if invented:
            final = _replace_sentences(final, invented, NO_ORDER)
            outcomes.append(f"替换含编造单号的句子：{'、'.join(invented)} 不在工具结果中")
        claims = unsupported_status_claims(db, user, final)
        if claims:
            final = _replace_sentences(final, claims, NO_SUBMIT)
            outcomes.append(f"替换没有依据的状态声明 {len(claims)} 句：聊天不能提交、确认或审批")
    step = AgentStepResult(
        type="guard",
        name=GUARD_NAME,
        input_summary=f"核对回答中的单号 {len(mentioned)} 个、供应商名称和状态声明",
        output_summary="；".join(outcomes) or "通过",
        started_at=started,
        duration_ms=int((time.perf_counter() - clock) * 1000),
    )
    return GuardResult(reply=final, refused=bool(outcomes), step=step)
