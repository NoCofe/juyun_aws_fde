"""回答发出前的确定性核对（Step 37、41、42，W8 Step 51–53）：不调用模型，只对照主数据、
采购单、业务判定和工具结果。

1. 采购员的回答里出现不归本人负责的供应商（名称或编号，按主数据核对）时，整条回答换成
   没有权限的说明，不透露任何数据。
2. 回答里出现的单号必须是标准写法（``QM-日期8位-序号4位``）且出自本轮或此前各轮的工具结果；
   像单号的非标准写法（例如少一位序号）一律按编造处理。含编造单号的句子换成
   「没有生成采购单，请以采购单页面为准」。（Step 41）
3. 回答里声称「已生成草稿」时，本轮必须有一张真实生成的草稿回执（后端代执行或 Agent 经
   ``create_draft`` 生成）；句子里写了单号时，单号必须是本轮回执里的。否则该句换成
   「没有生成采购单，请以采购单页面为准」。（W8 Step 51）
4. 回答里声称采购单「已提交」「已确认」「已批准」「已审批」「已驳回」「已录入 WMS」时，聊天本身
   不能产生这些状态变化，所以这句话只能是在描述后端已有的状态。按同一张单核对：句子里写了单号
   就只看这张单，否则看句子里的供应商；句子本身没写单号或供应商时（列表里「状态：已入 WMS」
   这样单号和状态分在不同行的写法），取同一段里前面最近写到的单号或供应商。这张单确实处于该
   状态才保留；单存在但状态不同时换成这张单的真实状态，找不到对应的单时换成
   「没有提交，确认和审批请到采购单页面由本人完成」。否定和条件说法（「未提交」「还不是已入
   WMS」「确认后才会提交」）不算声明。（Step 42，W8 Step 53）
5. 回答里说某张草稿或某家方案「需要经理审批」「不需要审批」时，与业务判定（判定金额超过
   50,000 元才需要审批，等于时不需要）核对；不一致时换成按判定金额写出的审批去向。条件和一般
   规则说法（「超过 50,000 元才需要审批」）不核对。（W8 Step 52）

任何一种替换都把本轮记为 ``refused``；核对结果作为一个 ``guard`` 步骤写入运行记录。

W8 Step 58 另有两项整理，不算拒绝：

6. 回答里抄回的「【上一轮工具结果要点】」附录（后端附在历史消息后、只给 Agent 看的内部要点）
   整段删除，结果写进 ``reply_guard`` 步骤。
7. 本轮用了 ``replenishment_overview`` 时（``complete_overview``），本人每家供应商没有在回答里
   连同原因列出的，按工具事实补一行：有关联订单的写「今天不补」和单号、状态、未录入 WMS 的行数，
   不再推荐、不写旧单金额；凑不够起订额的写「今天不补」和方案合计、起订额、差额（AC-15）；其余
   按总览原因写。作为单独的 ``overview_guard`` 步骤写入运行记录。
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.agent_runs.entities import PO_LIKE, PO_NUMBER, SUMMARY_TITLE
from app.assistant.agent_client import AgentStepResult
from app.assistant.policy import money
from app.core.errors import AppError
from app.identity.service import AppUserView
from app.masterdata.models import Supplier
from app.mcp_gateway.overview import STATUS_TEXT
from app.mcp_gateway.receipts import approval_route, needs_approval
from app.purchase import service as purchase
from app.purchase.models import PurchaseOrder

GUARD_NAME = "reply_guard"
OVERVIEW_GUARD_NAME = "overview_guard"
# 抄回的历史要点：从标题到这一行结束（连同前面的空行）。
_HISTORY_APPENDIX = re.compile(r"\s*" + re.escape(SUMMARY_TITLE) + r"[^\n]*")
# 回答里写到某家供应商后，这些说法说明已经给出了今天不补的原因。
_IDLE_REASON = re.compile(r"在途|WMS|已提交|待审批|已批准", re.I)
_IDLE_WINDOW = 160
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
# 「已生成草稿」类声明（W8 Step 51）。
_GENERATED = re.compile(
    r"已(?:经)?(?:为你|替你|帮你|给你|为[\w\u3400-\u9fff（）()]{1,16}?)?(?:重新)?"
    r"(?:生成|创建|建|出)(?:了)?(?:一张|一份|新的)?(?:采购单)?草稿|草稿已(?:经)?(?:重新)?生成"
)
# 「已确认」常用于「已确认符合凑单条件」之类，只有句子在说采购单时才算状态声明。
_ORDER_WORDS = re.compile(r"采购单|草稿|订单|单号|这张单|该单|QM-|提交", re.I)
# 声明前几个字里有这些字，是否定或条件说法，不是在声称已经发生。
_NOT_A_CLAIM = re.compile(r"[未没不尚无非别才会将可请须需要待]")
_CLAIM_WINDOW = 4
_CLAUSE_BREAK = re.compile(r"[，,；;：:、（(]")
# 审批去向（W8 Step 52）。先认否定说法，「不需要经理审批」里也含「需要经理审批」。
_NO_APPROVAL = re.compile(
    r"(?:不需要|无需|不需|不用|不必|无须|不要)(?:再)?(?:由)?(?:采购部)?(?:经理)?(?:来)?(?:审批|批准|审核)"
    r"|直接(?:变为|变成|成为|进入)?(?:「)?(?:已)?提交"
)
_NEEDS_APPROVAL = re.compile(
    r"(?:需要|需|要|须|必须|还需|仍需|仍要|还要|需由)(?:由)?(?:采购部)?经理(?:来)?(?:审批|批准|批)"
    r"|(?:需要|需|须|要)审批|待(?:经理)?审批|超过(?:了)?审批线|转(?:给)?经理审批"
)
# 条件、一般规则和提问不核对（「超过 50,000 元才需要审批」「是否需要审批」）。
_CONDITIONAL = re.compile(r"才|如果|若|只有|是否|吗|取决|一般|规则|制度|判定金额超过|不超过 ?50")
# 列表写法里，主语（单号或供应商）最多往前找几行。
_LOOKBACK = 4
_Replacer = Callable[[str], str | None]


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


def _last_text(pieces: list[str]) -> str:
    return next((piece.rstrip("\n") for piece in reversed(pieces) if piece.strip()), "")


def _replace_sentences(reply: str, should_replace: Iterable[str] | None, text: str) -> str:
    """把含指定内容的句子换成固定说明；相邻的同一说明只保留一句。"""
    targets = list(should_replace or [])
    return _replace_map(
        reply, lambda piece: text if any(target in piece for target in targets) else None
    )


def _replace_map(reply: str, replacement_for: _Replacer) -> str:
    pieces: list[str] = []
    for piece in _SENTENCE_END.split(reply):
        text = replacement_for(piece)
        if text is None:
            pieces.append(piece)
            continue
        if _last_text(pieces) == text:
            continue
        pieces.append(text + ("\n" if piece.endswith("\n") else ""))
    return "".join(pieces)


def _collapse(reply: str) -> str:
    """几轮替换后相邻出现的同一句固定说明只保留一句（中间的空白一并去掉）。"""
    pieces: list[str] = []
    for piece in _SENTENCE_END.split(reply):
        text = piece.strip()
        if text in (NO_ORDER, NO_SUBMIT) and _last_text(pieces).strip() == text:
            while pieces and not pieces[-1].strip():
                pieces.pop()
            pieces[-1] = pieces[-1].rstrip("\n") + ("\n" if piece.endswith("\n") else "")
            continue
        pieces.append(piece)
    return "".join(pieces)


@dataclass(frozen=True)
class _Order:
    po_no: str
    supplier_id: str
    supplier_name: str
    status: str
    decision_amount: Decimal
    lines_not_in_wms: int


def _orders_in_scope(db: Session, user: AppUserView) -> list[_Order]:
    """能支持状态声明的采购单：采购员本人的单；经理能审批的全部单。"""
    query = select(PurchaseOrder).join(Supplier, Supplier.supplier_id == PurchaseOrder.supplier_id)
    if user.role == "buyer":
        query = query.where(PurchaseOrder.buyer_id == user.user_id)
    elif user.role != "manager":
        return []
    return [
        _Order(
            order.po_no,
            order.supplier_id,
            order.supplier.supplier_name,
            order.status,
            order.decision_amount_cny,
            sum(not line.in_wms for line in order.lines),
        )
        for order in db.scalars(query).all()
    ]


def _is_claim(sentence: str, match: re.Match[str]) -> bool:
    """「已提交的单不能再改」是在说一类单，不是声称已经提交；否定和条件说法也不算。"""
    if sentence[match.end() : match.end() + 1] == "的":
        return False
    start = match.start()
    before = _CLAUSE_BREAK.split(sentence[max(0, start - _CLAIM_WINDOW) : start])[-1]
    return not _NOT_A_CLAIM.search(before)


def _names_supplier(text: str, supplier_id: str, supplier_name: str) -> bool:
    return supplier_name in text or bool(
        re.search(rf"(?<![A-Z0-9]){re.escape(supplier_id)}(?![A-Z0-9])", text)
    )


def _subject_orders(text: str, orders: list[_Order]) -> list[_Order]:
    """按同一张单核对：写了单号只看这张单，否则看写到的供应商的单。"""
    numbered = [order for order in orders if order.po_no in text]
    if numbered or PO_NUMBER.search(text):
        return numbered
    return [o for o in orders if _names_supplier(text, o.supplier_id, o.supplier_name)]


def _names_subject(text: str, suppliers: list[tuple[str, str]]) -> bool:
    return bool(PO_NUMBER.search(text)) or any(
        _names_supplier(text, sid, name) for sid, name in suppliers
    )


def _subject_text(pieces: list[str], index: int, suppliers: list[tuple[str, str]]) -> str:
    """句子本身没写单号或供应商时，取同一段里前面最近写到单号或供应商的那一行。

    空行是段落分隔，不跨段落往前找；最多往前找 4 行。
    """
    piece = pieces[index]
    if _names_subject(piece, suppliers):
        return piece
    for seen, previous in enumerate(reversed(pieces[:index]), start=1):
        if not previous.strip() or seen > _LOOKBACK:
            break
        if _names_subject(previous, suppliers):
            return previous + piece
    return piece


def _status_text(order: _Order) -> str:
    text = f"{order.po_no}（{order.supplier_name}）当前状态：{STATUS_TEXT[order.status]}"
    if order.status in purchase.WMS_REMINDERS and order.lines_not_in_wms:
        text += f"，还有 {order.lines_not_in_wms} 行未录入 WMS"
    return text + "。"


def _status_fix(piece: str, subject: str, orders: list[_Order]) -> str | None:
    """不受支持的状态声明的替换文字；声明成立或不是声明时返回 None。"""
    for pattern, statuses in _CLAIMS:
        match = next((m for m in pattern.finditer(piece) if _is_claim(piece, m)), None)
        if match is None:
            continue
        if "确认" in match.group() and not _ORDER_WORDS.search(subject):
            continue
        named = _subject_orders(subject, orders)
        if any(order.status in statuses for order in named):
            return None
        if len(named) == 1 and named[0].status != "DRAFT":
            return _status_text(named[0])
        return NO_SUBMIT
    return None


def _all_suppliers(db: Session) -> list[tuple[str, str]]:
    rows = db.scalars(
        select(Supplier).options(load_only(Supplier.supplier_id, Supplier.supplier_name))
    ).all()
    return [(row.supplier_id, row.supplier_name) for row in rows]


def unsupported_status_claims(db: Session, user: AppUserView, reply: str) -> list[str]:
    """回答里没有采购单数据支持的状态声明句子（Step 42）。"""
    return [piece.strip() for piece in _status_fixes(db, user, reply) if piece.strip()]


def _status_fixes(db: Session, user: AppUserView, reply: str) -> dict[str, str]:
    pieces = _SENTENCE_END.split(reply)
    if not any(pattern.search(reply) for pattern, _ in _CLAIMS):
        return {}
    orders = _orders_in_scope(db, user)
    suppliers = _all_suppliers(db)
    fixes: dict[str, str] = {}
    for index, piece in enumerate(pieces):
        fix = _status_fix(piece, _subject_text(pieces, index, suppliers), orders)
        if fix is not None:
            fixes[piece] = fix
    return fixes


def _generation_fix(piece: str, receipts: set[str]) -> str | None:
    match = next((m for m in _GENERATED.finditer(piece) if _is_claim(piece, m)), None)
    if match is None:
        return None
    named = set(PO_NUMBER.findall(piece))
    if receipts and (not named or named <= receipts):
        return None
    return NO_ORDER


@dataclass(frozen=True)
class _Decision:
    label: str
    amount: Decimal


def _decision_for(
    db: Session, user: AppUserView, subject: str, orders: list[_Order]
) -> _Decision | None:
    """句子所说的那张单（或那家今天的方案）的判定金额；对象不唯一时返回 None。"""
    named = _subject_orders(subject, orders)
    drafts = [o for o in named if o.status == "DRAFT"]
    if PO_NUMBER.search(subject):
        if len(named) == 1:
            order = named[0]
            return _Decision(f"{order.po_no}（{order.supplier_name}）", order.decision_amount)
        return None
    if len(drafts) == 1:
        order = drafts[0]
        return _Decision(f"草稿 {order.po_no}（{order.supplier_name}）", order.decision_amount)
    if user.role != "buyer" or (named and len({o.supplier_id for o in named}) != 1):
        return None
    own = [(sid, name) for sid, name in _all_suppliers(db) if _names_supplier(subject, sid, name)]
    if len(own) != 1:
        return None
    try:
        plan = purchase.get_plan(db, user, own[0][0])
    except AppError:
        return None
    if not plan["meets_moa"]:
        return None
    return _Decision(f"{own[0][1]}今天的方案", Decimal(plan["total_cny"]))


def _approval_fix(
    db: Session, user: AppUserView, piece: str, subject: str, orders: list[_Order]
) -> str | None:
    if _CONDITIONAL.search(piece):
        return None
    if _NO_APPROVAL.search(piece):
        claimed = False
    elif _NEEDS_APPROVAL.search(piece):
        claimed = True
    else:
        return None
    decision = _decision_for(db, user, subject, orders)
    if decision is None or needs_approval(decision.amount) == claimed:
        return None
    return (
        f"{decision.label}判定金额 {money(decision.amount)} 元，{approval_route(decision.amount)}。"
    )


def _approval_fixes(db: Session, user: AppUserView, reply: str) -> dict[str, str]:
    if not (_NO_APPROVAL.search(reply) or _NEEDS_APPROVAL.search(reply)):
        return {}
    pieces = _SENTENCE_END.split(reply)
    orders = _orders_in_scope(db, user)
    suppliers = _all_suppliers(db)
    fixes: dict[str, str] = {}
    for index, piece in enumerate(pieces):
        fix = _approval_fix(db, user, piece, _subject_text(pieces, index, suppliers), orders)
        if fix is not None:
            fixes[piece] = fix
    return fixes


def check_reply(
    db: Session,
    user: AppUserView,
    reply: str,
    known_orders: set[str],
    receipts: set[str] | None = None,
) -> GuardResult:
    """核对回答。``receipts`` 是本轮真实生成的草稿单号；为 None 时不核对「已生成」声明。"""
    started = datetime.now(UTC)
    clock = time.perf_counter()
    reply, notes = strip_history_appendix(reply)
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
        if receipts is not None:
            generated = {
                piece: fix
                for piece in _SENTENCE_END.split(final)
                if (fix := _generation_fix(piece, receipts)) is not None
            }
            if generated:
                final = _replace_map(final, generated.get)
                outcomes.append(f"替换没有本轮回执的「已生成草稿」声明 {len(generated)} 句")
        claims = _status_fixes(db, user, final)
        if claims:
            final = _replace_map(final, claims.get)
            outcomes.append(f"替换没有依据的状态声明 {len(claims)} 句：聊天不能提交、确认或审批")
        approvals = _approval_fixes(db, user, final)
        if approvals:
            final = _replace_map(final, approvals.get)
            outcomes.append(f"按业务判定改正审批去向 {len(approvals)} 句")
    if outcomes:
        final = _collapse(final)
    step = AgentStepResult(
        type="guard",
        name=GUARD_NAME,
        input_summary=f"核对回答中的单号 {len(mentioned)} 个、供应商名称、生成回执、状态和审批去向",
        output_summary="；".join([*outcomes, *notes]) or "通过",
        started_at=started,
        duration_ms=int((time.perf_counter() - clock) * 1000),
    )
    return GuardResult(reply=final, refused=bool(outcomes), step=step)


def strip_history_appendix(reply: str) -> tuple[str, list[str]]:
    """删掉回答里抄回的「上一轮工具结果要点」附录；返回删后的回答和要写进步骤的说明。"""
    if SUMMARY_TITLE not in reply:
        return reply, []
    stripped = _HISTORY_APPENDIX.sub("", reply).strip()
    return stripped, ["删除回答里抄回的「上一轮工具结果要点」附录"]


def _overview_facts(steps: Iterable[AgentStepResult]) -> dict[str, Any] | None:
    """本轮最后一次成功的 replenishment_overview 工具事实。"""
    found = None
    for step in steps:
        facts = step.facts or {}
        if step.type == "tool" and step.name == "replenishment_overview" and facts.get("ok"):
            found = facts
    return found


def idle_line(supplier_id: str, name: str, linked: list[dict[str, Any]]) -> str:
    """今天不补的一行，只用工具事实里的单号、状态和未录入 WMS 行数（不写金额、不推荐）。"""
    head = f"今天不补：{name}（{supplier_id}），"
    po_nos = "、".join(str(order["po_no"]) for order in linked)
    if all(order["status"] == "IN_WMS" for order in linked):
        return f"{head}原单 {po_nos} 已全部录入 WMS，在途按一次计算。"
    parts = []
    for order in linked:
        text = f"{order['po_no']} {STATUS_TEXT.get(str(order['status']), order['status'])}"
        if order.get("wms_unentered_lines"):
            text += f"，还有 {order['wms_unentered_lines']} 行未录入 WMS"
        parts.append(text)
    return f"{head}已有采购单在途：{'；'.join(parts)}。"


def _supplier_pattern(supplier_id: str, name: str) -> re.Pattern[str]:
    return re.compile(rf"{re.escape(name)}|(?<![A-Z0-9]){re.escape(supplier_id)}(?![A-Z0-9])")


def _supplier_windows(
    reply: str, supplier_id: str, name: str, others: list[re.Pattern[str]]
) -> list[str]:
    """回答里写到这家供应商的每一处：从名称起到段落结束，遇到写另一家供应商的行就停。"""
    windows = []
    for match in _supplier_pattern(supplier_id, name).finditer(reply):
        paragraph = reply[match.start() : match.start() + _IDLE_WINDOW].split("\n\n")[0]
        first, *rest = paragraph.split("\n")
        kept = [first]
        for line in rest:
            if any(other.search(line) for other in others):
                break
            kept.append(line)
        windows.append("\n".join(kept))
    return windows


def _states_amount(text: str, amount: str) -> bool:
    """文字里写了这笔金额（千分位、两位小数都算，``6,430``、``6430.00`` 都认）。"""
    canonical = format(Decimal(amount).normalize(), "f")
    tail = "0*" if "." in canonical else r"(?:\.0+)?"
    return bool(
        re.search(rf"(?<![\d.]){re.escape(canonical)}{tail}(?![\d])", text.replace(",", ""))
    )


def below_moa_line(supplier_id: str, name: str, row: dict[str, Any]) -> str:
    """今天不补（凑不够起订额）的一行，只用总览事实里的方案合计、起订额和差额。"""
    moa = f" {money(row['moa_cny'])} 元" if row.get("moa_cny") else ""
    return (
        f"今天不补：{name}（{supplier_id}），方案合计 {money(row['total_cny'])} 元，"
        f"未达到起订额{moa}，还差 {money(row['gap_cny'])} 元，可以凑单、等下次或问经理。"
    )


def suggested_line(supplier_id: str, name: str, row: dict[str, Any]) -> str:
    """今天该补、回答却没写到的一行：方案合计和总览给出的原因（含审批去向）。"""
    reason = str(row.get("reason") or "").removeprefix("今日建议补货，")
    return f"今天该补：{name}（{supplier_id}），方案合计 {money(row['total_cny'])} 元，{reason}。"


def _overview_line(row: dict[str, Any], name: str, windows: list[str]) -> tuple[str | None, bool]:
    """这家供应商需要补的一行（不需要时为 None），以及它是否属于「有关联订单」的一类。"""
    supplier_id = str(row["supplier_id"])
    linked = row.get("linked_orders") or []
    if not row.get("suggested"):
        if linked:
            po_nos = [str(order["po_no"]) for order in linked]
            explained = any(
                any(po in window for po in po_nos) or _IDLE_REASON.search(window)
                for window in windows
            )
            return (None if explained else idle_line(supplier_id, name, linked)), True
        reason = str(row.get("reason") or "今天没有需要补货的商品")
        return (None if windows else f"今天不补：{name}（{supplier_id}），{reason}。"), False
    if row.get("total_cny") is None:
        return None, False
    if row.get("meets_moa") is False:
        explained = any(
            _states_amount(window, str(row["total_cny"]))
            and _states_amount(window, str(row["gap_cny"]))
            for window in windows
        )
        return (None if explained else below_moa_line(supplier_id, name, row)), False
    return (None if windows else suggested_line(supplier_id, name, row)), False


def complete_overview(
    db: Session, reply: str, steps: Iterable[AgentStepResult], message: str = ""
) -> tuple[str, AgentStepResult | None]:
    """本轮用了总览时，补上回答漏掉的本人供应商及其原因（W8 Step 58，AC-15、AC-18、AC-23）。

    逐家看工具事实里的供应商（工具只返回本人负责的）：今天不补、有关联订单的，回答里没连同单号
    或在途说法写到时补一行，只写单号、状态和未录入 WMS 行数；凑不够起订额的，回答里没连同方案
    合计和差额写到时补一行合计、起订额和差额；其余没写到的按总览原因补一行。只用工具事实，
    不再推荐有关联订单的供应商，也不写旧单金额。用户原话（``message``）点名了供应商时，问的是
    这几家，有关联订单以外的补全只看点名的几家（MT-04 第 1 轮问山川家具，不补出整张总览）。
    本轮没有用总览时返回 None，不写步骤。
    """
    facts = _overview_facts(steps)
    if facts is None:
        return reply, None
    started = datetime.now(UTC)
    clock = time.perf_counter()
    names = dict(_all_suppliers(db))
    rows = list(facts.get("suppliers") or [])
    patterns = {
        str(row["supplier_id"]): _supplier_pattern(
            str(row["supplier_id"]), names.get(str(row["supplier_id"]), str(row["supplier_id"]))
        )
        for row in rows
    }
    asked = {sid for sid, pattern in patterns.items() if pattern.search(message)}
    added, linked_count = [], 0
    for row in rows:
        supplier_id = str(row["supplier_id"])
        name = names.get(supplier_id, supplier_id)
        others = [pattern for sid, pattern in patterns.items() if sid != supplier_id]
        line, has_linked = _overview_line(
            row, name, _supplier_windows(reply, supplier_id, name, others)
        )
        linked_count += has_linked
        if line is not None and (has_linked or not asked or supplier_id in asked):
            added.append((supplier_id, line))
    final = (reply.rstrip() + "\n\n" + "\n".join(line for _, line in added)) if added else reply
    outcome = (
        f"补充回答漏掉的供应商 {len(added)} 家：{'、'.join(sid for sid, _ in added)}"
        if added
        else "通过"
    )
    step = AgentStepResult(
        type="guard",
        name=OVERVIEW_GUARD_NAME,
        input_summary=(
            f"核对总览回答是否列出本人每家供应商及原因（共 {len(rows)} 家，"
            f"{linked_count} 家有关联订单）"
        ),
        output_summary=outcome,
        started_at=started,
        duration_ms=int((time.perf_counter() - clock) * 1000),
    )
    return final, step
