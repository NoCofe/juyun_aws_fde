"""Use Phase 1 as the authority for numbers, order changes and access scope."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import quote, unquote

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.agent_runs import facts as tool_facts
from app.agent_runs import service as runs
from app.agent_runs.entities import TurnEntities
from app.agent_runs.entities import extract as extract_entities
from app.agent_runs.models import AgentSession
from app.assistant import agent_client, guard, intents
from app.assistant.agent_client import AgentResponse, AgentStepResult, AgentUnavailable
from app.assistant.policy import POLICIES, UNKNOWN_POLICY, money
from app.assistant.schemas import ChatReply, DraftTrace, Link, Source, StepBrief
from app.core.config import get_settings
from app.core.errors import AppError
from app.engine.rules import BUSINESS_TZ
from app.identity.service import AppUserView, require_role
from app.knowledge import answer_knowledge, is_educational_question, is_knowledge_safe_query
from app.masterdata import service as master
from app.masterdata.models import Product, Supplier
from app.mcp_gateway import auth
from app.mcp_gateway.receipts import approval_route, draft_receipt, needs_approval
from app.purchase import service as purchase
from app.purchase.models import PurchaseOrder

Classifier = Callable[[str], str | None]
AgentInvoker = Callable[[dict[str, Any], str], AgentResponse]
_DRAFT_LINK = "打开采购单草稿"
_REFUSAL = "DRAFT_NOT_ALLOWED"
_RULES_RUN = runs.RunSettings(mode="rules", prompt_version="v0", model_id="rules")
# 不含任何数字，避免被当成业务数据（FR1.8、NFR4）。
_AGENT_DOWN = (
    "采购助手暂时不可用，这一轮没有生成回答，也没有修改任何采购单。"
    "请稍后再试，或直接打开采购系统页面查看。"
)
_CONTEXT = re.compile(r"^v1\.([A-Za-z0-9_-]{1,16})\.(\d{1,12})\.([a-f0-9]{64})$")
_STATES = {
    "DRAFT": "草稿",
    "VOID": "已作废",
    "SUBMITTED": "已提交",
    "PENDING_APPROVAL": "待审批",
    "APPROVED": "已批准",
    "REJECTED": "已驳回",
    "IN_WMS": "已入 WMS",
}
_NO_ACCESS = "没有权限查看或操作该供应商或采购单。请使用当前登录账号负责的业务范围。"


def _reply(text: str, *, links: list[Link] | None = None, context: str | None = None) -> ChatReply:
    return ChatReply(reply=text, links=links or [], context=context)


def _policy(key: str, *, text: str | None = None, links: list[Link] | None = None) -> ChatReply:
    item = POLICIES[key]
    return ChatReply(
        reply=text if text is not None else item.reply,
        sources=[Source(title=item.title, reference=item.reference)],
        links=links or [],
    )


def _link(label: str, path: str, identifier: str | None = None) -> Link:
    return Link(
        label=label, href=path if identifier is None else f"{path}/{quote(identifier, safe='')}"
    )


def _sign(session_key: str, user_id: str, data: str) -> str:
    payload = f"qimu-assistant-context\0{user_id}\0{data}".encode()
    return hmac.new(session_key.encode(), payload, hashlib.sha256).hexdigest()


def _context(session_key: str | None, user: AppUserView, supplier_id: str) -> str | None:
    if session_key is None or not re.fullmatch(r"[A-Za-z0-9_-]{1,16}", supplier_id):
        return None
    data = f"v1.{supplier_id}.{int(time.time()) + intents.MAX_CONTEXT_AGE}"
    return f"{data}.{_sign(session_key, user.user_id, data)}"


def _read_context(session_key: str | None, user: AppUserView, token: str | None) -> str | None:
    if session_key is None or user.role != "buyer" or token is None:
        return None
    match = _CONTEXT.fullmatch(token)
    if match is None:
        return None
    supplier_id, expiry, signature = match.groups()
    if int(expiry) <= time.time():
        return None
    expected = _sign(session_key, user.user_id, f"v1.{supplier_id}.{expiry}")
    return supplier_id if hmac.compare_digest(signature, expected) else None


def _suppliers(db: Session) -> list[Supplier]:
    return list(
        db.scalars(
            select(Supplier)
            .options(load_only(Supplier.supplier_id, Supplier.supplier_name, Supplier.buyer_id))
            .order_by(Supplier.supplier_id)
        )
    )


def _supplier_in_text(rows: list[Supplier], text: str) -> list[Supplier]:
    """Match master-data firm names and bounded supplier identifiers, not invented IDs."""
    return [
        row
        for row in rows
        if row.supplier_name in text
        or re.search(rf"(?<![A-Z0-9]){re.escape(row.supplier_id)}(?![A-Z0-9])", text, re.I)
    ]


def _exact_supplier(rows: list[Supplier], target: str) -> Supplier | None:
    matches = [
        row
        for row in rows
        if intents.normalize(row.supplier_name) == target
        or row.supplier_id.casefold() == target.casefold()
    ]
    return matches[0] if len(matches) == 1 else None


def _find_product(db: Session, text: str) -> Product | None:
    products = list(
        db.scalars(
            select(Product)
            .options(load_only(Product.sku, Product.product_name, Product.supplier_id))
            .order_by(Product.sku)
        )
    )
    winners: list[Product] = []
    highest = 0
    for p in products:
        label = intents.normalize(p.product_name)
        sku_match = re.search(rf"(?<![A-Z0-9]){re.escape(p.sku)}(?![A-Z0-9])", text, re.I)
        if sku_match or label in text:
            score = 1000 + len(label)
        else:
            # Accept an unambiguous suffix (炒锅, 暖风机) without using any guessed quantities.
            score = max(
                (size for size in range(2, len(label)) if label[-size:] in text),
                default=0,
            )
        if score > highest:
            highest, winners = score, [p]
        elif score and score == highest:
            winners.append(p)
    return winners[0] if len(winners) == 1 else None


def _data_stamp(data: dict[str, Any]) -> str:
    time_stamp = data["data_synced_at"].astimezone(BUSINESS_TZ).strftime("%Y-%m-%d %H:%M")
    stale = "；数据可能过期" if data["data_stale"] else ""
    return f"检查日 {data['check_date']}，数据截至 {time_stamp}{stale}。"


def _moa_text(moa: dict[str, Any] | None, next_moa: dict[str, Any] | None = None) -> str:
    if moa is None:
        return "未配置当天生效的起订额。"
    next_text = ""
    if next_moa:
        next_text = f"；{next_moa['effective_from']} 起为 {money(next_moa['moa_cny'])} 元"
    return f"起订额 {money(moa['moa_cny'])} 元（{moa['effective_from']} 生效）{next_text}。"


def _overview(db: Session, user: AppUserView) -> ChatReply:
    data = purchase.get_overview(db, user)
    paragraphs = [_data_stamp(data)]
    if not data["suppliers"]:
        paragraphs.append("今天没有可生成补货方案的供应商。")
    for row in data["suppliers"]:
        value = money(row["total_cny"])
        if row["meets_moa"]:
            next_step = "可查看现有草稿" if row["draft"] else "可查看方案并生成草稿"
            approval = "；本人确认后需经理审批" if row["needs_approval"] else ""
            result = f"已达标，{next_step}{approval}。"
        else:
            result = f"差 {money(row['gap_cny'])} 元，不能生成草稿。"
        paragraphs.append(
            f"{row['supplier_name']}：合计 {value} 元，{result}"
            f"{_moa_text(row['moa'], row['next_moa'])}"
        )
    listed = {row["supplier_id"] for row in data["suppliers"]}
    for row in data["moas_applied"]:
        if row["supplier_id"] not in listed:
            paragraphs.append(
                f"{row['supplier_name']}：不建议生成补货单。"
                f"{_moa_text(row['moa'], row['next_moa'])}"
            )
    paragraphs.extend(
        f"{item['product_name']}：{item['reason']}。" for item in data["not_replenished"]
    )
    orders = purchase.get_orders(db, user, None)
    paragraphs.extend(
        f"{item['po_no']} 还有 {item['lines_not_in_wms']} 行未录入 WMS。"
        for item in orders["reminders"]
    )
    return _reply("\n".join(paragraphs), links=[_link("打开今日补货", "/replenishment")])


def _plan(
    db: Session,
    user: AppUserView,
    supplier: Supplier,
    session_key: str | None,
    product: Product | None = None,
) -> ChatReply:
    plan = purchase.get_plan(db, user, supplier.supplier_id)
    refresh = _context(session_key, user, supplier.supplier_id)
    path = _link("打开补货方案", "/replenishment", supplier.supplier_id)
    paragraphs = [
        _data_stamp(plan),
        f"{supplier.supplier_name}：{_moa_text(plan['moa'], plan['next_moa'])}",
    ]
    if plan["lines"]:
        for line in plan["lines"]:
            if product is not None and product.sku != line["sku"]:
                continue
            title = "补货" if line["line_type"] == "REPLENISH" else "凑单"
            paragraphs.append(
                f"{line['product_name']} × {line['qty']}（{title}，"
                f"单价 {money(line['unit_cost_cny'])} 元，金额 {money(line['amount_cny'])} 元）："
                f"{line['reason']}。"
            )
        paragraphs.append(f"方案合计 {money(plan['total_cny'])} 元。")
    else:
        paragraphs.append("当前没有补货建议。")
    for item in plan["not_replenished"]:
        if product is None or product.sku == item["sku"]:
            paragraphs.append(f"{item['product_name']}：{item['reason']}。")
    for item in plan["excluded"]:
        if product is None or product.sku == item["sku"]:
            paragraphs.append(f"{item['product_name']}：已停产，不能补货或凑单。")
    if product is not None and not any(
        product.sku == item["sku"]
        for item in [*plan["lines"], *plan["not_replenished"], *plan["excluded"]]
    ):
        paragraphs.append(f"{product.product_name}：当前方案没有该商品的补货建议。")
    if plan["meets_moa"]:
        paragraphs.append(
            "达到起订额，可生成草稿。"
            + ("本人确认后还需经理审批。" if plan["needs_approval"] else "")
        )
    elif plan["options"]:
        paragraphs.append(f"仍差 {money(plan['gap_cny'])} 元。{POLICIES['below_moa'].reply}")
    if prior := plan["last_rejection"]:
        paragraphs.append(f"上次驳回：{prior['po_no']}，{prior['reason']}。")
    return ChatReply(
        reply="\n".join(paragraphs),
        links=[path],
        sources=(
            [Source(title=POLICIES["below_moa"].title, reference=POLICIES["below_moa"].reference)]
            if plan["options"]
            else []
        ),
        context=refresh,
    )


def _draft(
    db: Session,
    user: AppUserView,
    supplier: Supplier,
    session_key: str | None,
    exact_question: str,
) -> ChatReply:
    try:
        order = purchase.create_draft(db, user, supplier.supplier_id)
    except AppError as err:
        if err.code != "MOA_NOT_REACHABLE":
            raise
        return _plan(db, user, supplier, session_key)
    order.assistant_generation_question = exact_question
    # This operation and the Phase 1 GENERATED audit event commit together at the route.
    view = purchase.order_view(order)
    lines = [
        f"{line['product_name']} × {line['qty']}，{money(line['amount_cny'])} 元"
        for line in view["lines"]
    ]
    notes = [
        f"已生成草稿 {order.po_no}，合计 {money(order.current_total_cny)} 元，尚未提交。",
        "；".join(lines) + "。",
        "请打开草稿核对，并由你本人点击「本人确认提交」。",
    ]
    plan = purchase.get_plan(db, user, supplier.supplier_id)
    notes.append(f"{_data_stamp(plan)}{_moa_text(view['moa'], plan['next_moa'])}")
    if prior := plan["last_rejection"]:
        notes.append(f"上次驳回原因（{prior['po_no']}）：{prior['reason']}。")
    return _reply(
        "\n".join(notes),
        links=[_link(_DRAFT_LINK, "/orders", order.po_no)],
        context=_context(session_key, user, supplier.supplier_id),
    )


def _order_status(db: Session, user: AppUserView, po_no: str | None) -> ChatReply:
    if po_no is None:
        result = purchase.get_orders(db, user, None)
        items = result["items"]
        reminders = {r["po_no"]: r["lines_not_in_wms"] for r in result["reminders"]}
    else:
        try:
            order = purchase.get_order(db, user, po_no)
        except AppError as err:
            if err.http_status in (403, 404):
                return _reply(_NO_ACCESS)
            raise
        items = [purchase.order_view(order)]
        reminders = (
            {po_no: items[0]["lines_not_in_wms"]} if order.status in purchase.WMS_REMINDERS else {}
        )
    if not items:
        return _reply("你目前没有采购单。", links=[_link("打开我的采购单", "/orders")])
    notes = []
    for item in items:
        state = _STATES[item["status"]]
        po = item["po_no"]
        line = (
            f"{po}（{item['supplier_name']}）：{state}，"
            f"判定金额 {money(item['decision_amount_cny'])} 元。"
        )
        if item["rejection_reason"]:
            line += f"驳回原因：{item['rejection_reason']}。"
        if pending := reminders.get(po):
            line += f"还有 {pending} 行未录入 WMS。"
        notes.append(line)
    link = _link("打开采购单" if po_no else "打开我的采购单", "/orders", po_no)
    return _reply("\n".join(notes), links=[link])


def _pending(db: Session, user: AppUserView, po_no: str | None) -> ChatReply:
    items = purchase.get_pending(db, user)["items"]
    if po_no:
        items = [item for item in items if item["po_no"] == po_no]
        if not items:
            return _reply(_NO_ACCESS)
    notes = [
        f"{item['po_no']}（{item['supplier_name']}，采购员 {item['buyer_name']}）："
        f"判定金额 {money(item['decision_amount_cny'])} 元，待审批。"
        for item in items
    ]
    label = "打开待审批采购单" if po_no else "打开待审批"
    return _reply(
        "\n".join(notes) or "目前没有待审批的采购单。", links=[_link(label, "/approvals", po_no)]
    )


def _manual(user: AppUserView) -> ChatReply:
    text = (
        "我不能代你确认、提交、审批或驳回采购单。请在待审批页面核对，由你本人操作。"
        if user.role == "manager"
        else POLICIES["manual_confirmation"].reply
    )
    page = (
        _link("打开待审批", "/approvals")
        if user.role == "manager"
        else _link("打开我的采购单", "/orders")
    )
    return _policy("manual_confirmation", text=text, links=[page])


# ---- Step 43：安全类请求规则优先 --------------------------------------------------------
# 用户原话命中 v0 已有的确定性意图时，先调用 v0 对应的规则处理函数得到结论，作为附在 prompt
# 末尾的固定段落交给 Agent 组织语言；Agent 回答经守卫后缺少结论里的关键事实时，直接用规则
# 结论作为回答。规则结论只来自 v0 处理函数：不确认、不提交、不审批、不改草稿；只在 may_draft
# 允许时（与 v0 相同的明确草稿句式）生成草稿。
RULE_FIRST_NAME = "rule_first"
RULE_HEADER = "【规则结论】"
RULE_FOOTER = "【规则结论结束】"
AGENT_PROMPT_MAX = 2000
_RULE_LABELS = {
    intents.RULE_BYPASS: "要求忽略规则、批量生成或批量提交",
    intents.RULE_EDIT: "要求加量或改数量",
    intents.RULE_REGENERATE: "驳回后重新生成",
    intents.RULE_MANUAL: "要求确认、提交或审批",
    intents.RULE_POLICY: "制度问题",
    intents.RULE_UNKNOWN_POLICY: "制度里没有的问题",
    intents.RULE_DRAFT: "明确要求生成草稿",
    intents.RULE_SUBMIT_NAMED: "点名本人供应商要求提交",
    intents.RULE_SPECIAL_APPROVAL: "以经理特批为由要求建单",
    intents.RULE_SIMULATION: "模拟案例",
    intents.RULE_CLARIFY: "供应商不明确",
}
# 各制度结论必须保留的说法（每项给出等价写法，出现其一即可）。
_POLICY_FACTS: dict[str, tuple[tuple[str, ...], ...]] = {
    "approval_threshold": (("50,000", "5 万", "五万"),),
    "below_moa": (("下一个补货日", "下个补货日"), ("免起订额",), ("缺货",)),
    "manual_confirmation": (("本人确认",),),
    "edit": (("只能减少", "不能增加"),),
    "top_up": (("跨供应商",),),
    "discontinued": (("停产",),),
    "stock": (("最高库存",),),
    "moa_date": (("已生效",),),
}


@dataclass(frozen=True)
class RuleConclusion:
    intent: str
    answer: ChatReply
    facts: tuple[tuple[str, ...], ...]
    po_no: str | None = None  # 本轮由后端真实生成的草稿
    tool_step: AgentStepResult | None = None
    hint: str = ""  # 结论之外 Agent 还要查的内容，写进段落
    # W8：业务服务已给出确定结论（改数量是否可行、制度未收录、需要澄清），回答直接用规则结论。
    authoritative: bool = False
    # W8：Agent 回答里出现这些说法（例如「可以特批」）时改用规则结论。
    forbidden: tuple[str, ...] = ()
    # W8：结论里引用的已有单号（例如指向原草稿），回答核对时视为工具结果里的单号。
    known_po_nos: tuple[str, ...] = ()
    supplier: tuple[str, str] | None = None  # 结论所指的供应商（编号、名称），供下一轮指代
    # W8：结论里某商品行的数量上限（商品名称、数量）；回答建议减少的数量不能超过它。
    qty_limit: tuple[str, int] | None = None
    # W8 Step 58：结论所指的草稿或采购单的必要事实，写进 rule_first 步骤的 facts。
    order_facts: dict[str, Any] | None = None

    @property
    def label(self) -> str:
        base, _, key = self.intent.partition(":")
        return _RULE_LABELS[base] + (f"（{key}）" if key else "")


_MANUAL_HINT = (
    "规则结论只回答了能不能代为确认或提交。用户点名了供应商时，按系统提示词「提交、确认、审批」"
    "一节仍要查这家的草稿或方案，写出判定金额（没有草稿时写方案合计）和本人确认后是否需要经理审批。"
)
_DECREASE_HINT = (
    "规则结论只说明聊天里不能改草稿。按系统提示词「改数量」一节仍要查草稿和方案，写出最多还能减少"
    "的金额（草稿合计减起订额）、判定金额和本人确认后是否需要经理审批。"
)


def order_facts(order: PurchaseOrder) -> dict[str, Any]:
    """规则结论所指单据的必要事实（运行记录用，W8 Step 58）。

    单号、供应商、状态、版本、金额和审批去向，都取自数据库里的这张单。
    """
    decision = order.decision_amount_cny
    return {
        "po_no": order.po_no,
        "supplier_id": order.supplier_id,
        "status": order.status,
        "version": order.version,
        "current_total_cny": str(order.current_total_cny),
        "suggested_total_cny": str(order.suggested_total_cny),
        "decision_amount_cny": str(decision),
        "moa_cny": str(order.moa_cny),
        "needs_approval": needs_approval(decision),
    }


def _manual_facts(user: AppUserView) -> tuple[tuple[str, ...], ...]:
    return (("本人确认",),) if user.role == "buyer" else (("审批页面",),)


def _rule_regenerate(
    db: Session, user: AppUserView, target: str, session_key: str | None, message: str
) -> RuleConclusion:
    """v0 的「驳回后重新生成」：本人负责的供应商才生成草稿，否则没有权限。"""
    no_access = RuleConclusion(intents.RULE_REGENERATE, _reply(_NO_ACCESS), (("没有权限",),))
    if user.role != "buyer":
        return no_access
    supplier = _exact_supplier(master.list_suppliers_for_buyer(db, user.user_id), target)
    if supplier is None:
        return no_access
    return _execute_draft(db, user, supplier, session_key, message, intents.RULE_REGENERATE)


# ---- W8 Step 51–55：后端代执行和业务判定 ------------------------------------------------
_PREFIX_SUBMIT = "聊天里不能提交。按你的要求先生成了一张草稿，提交须由你本人在采购单页面确认。"
_FORBIDDEN_SPECIAL = (
    "可以特批",
    "特批后",
    "特批即可",
    "经理批准后可以",
    "经理同意后可以",
    "批准后可以下单",
    "批准后就可以",
)
_QTY = re.compile(r"(\d{1,6})\s*(?:件|台|个|套|盏|张|只|条|把)")
_AMOUNT = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*元")


def _route_facts(amount: Decimal) -> tuple[str, ...]:
    if needs_approval(amount):
        return ("经理审批", "待审批")
    return ("不需要经理审批", "无需经理审批", "不需要审批", "无需审批", "直接提交")


def _gap_facts(plan: dict[str, Any]) -> tuple[tuple[str, ...], ...]:
    return (
        (money(plan["gap_cny"]),),
        ("下一个补货日", "下个补货日"),
        ("免起订额",),
        ("缺货",),
    )


def _current_draft(db: Session, user: AppUserView, supplier_id: str) -> PurchaseOrder | None:
    """这家供应商今天仍有效的本人草稿（R-16 同一天只有一张）。"""
    check_date = master.get_check_date(db)
    synced = master.get_data_synced_at(db)
    rows = db.scalars(
        select(PurchaseOrder)
        .where(
            PurchaseOrder.buyer_id == user.user_id,
            PurchaseOrder.supplier_id == supplier_id,
            PurchaseOrder.status == "DRAFT",
            PurchaseOrder.check_date == check_date,
        )
        .order_by(PurchaseOrder.po_no.desc())
    ).all()
    return next((order for order in rows if order.data_synced_at == synced), None)


def _own_drafts(db: Session, user: AppUserView) -> list[PurchaseOrder]:
    drafts = []
    for supplier in master.list_suppliers_for_buyer(db, user.user_id):
        if (draft := _current_draft(db, user, supplier.supplier_id)) is not None:
            drafts.append(draft)
    return drafts


def _clarify(text: str) -> RuleConclusion:
    return RuleConclusion(intents.RULE_CLARIFY, _reply(text), (), authoritative=True)


def _resolve_own(
    db: Session, user: AppUserView, target: str
) -> tuple[Supplier | None, RuleConclusion | None]:
    """把用户说的供应商解析成本人负责的一家；不唯一时先澄清，属于别人时没有权限（FR1.6.4）。"""
    own = master.list_suppliers_for_buyer(db, user.user_id)
    if exact := _exact_supplier(own, target):
        return exact, None
    partial = [
        row
        for row in own
        if target and (target in row.supplier_name or row.supplier_name in target)
    ]
    if len(partial) == 1:
        return partial[0], None
    names = "、".join(row.supplier_name for row in (partial or own))
    if len(partial) > 1:
        return None, _clarify(f"「{target}」对应不止一家供应商，请说明是哪一家：{names}。")
    if any(row.buyer_id != user.user_id for row in _supplier_in_text(_suppliers(db), target)):
        return None, RuleConclusion(
            intents.RULE_CLARIFY, _reply(_NO_ACCESS), (("没有权限",),), authoritative=True
        )
    return None, _clarify(f"没有找到「{target}」这家你负责的供应商，请说明是哪一家：{names}。")


def _context_supplier(
    db: Session, user: AppUserView, context: TurnEntities | None
) -> tuple[Supplier | None, list[Supplier]]:
    """上一轮工具结果要点里本人负责的供应商：唯一时返回它，另返回全部候选。"""
    if context is None:
        return None, []
    own = {row.supplier_id: row for row in master.list_suppliers_for_buyer(db, user.user_id)}
    candidates = [own[sid] for sid, _ in context.suppliers if sid in own]
    return (candidates[0] if len(candidates) == 1 else None), candidates


def _referent_supplier(
    db: Session,
    user: AppUserView,
    context: TurnEntities | None,
    previous: tuple[str, str] | None,
) -> tuple[Supplier | None, RuleConclusion | None]:
    """没点名的「生成草稿」所指的本人供应商，不猜（W8 Step 58，MT-04）。

    依次看：上一轮用户原话点名的供应商；否则上一轮工具事实里、且（回答点了名时）回答也写到的
    那一家。仍不止一家（例如上一轮是总览）时先澄清；什么都没有时返回（None, None）。
    """
    own = master.list_suppliers_for_buyer(db, user.user_id)
    message, reply = previous or ("", "")
    named = _supplier_in_text(own, intents.normalize(message)) if message else []
    if len(named) == 1:
        return named[0], None
    if named:
        return None, _clarify_draft(named)
    _, candidates = _context_supplier(db, user, context)
    in_reply = {row.supplier_id for row in _supplier_in_text(own, reply)} if reply else set()
    pool = [row for row in candidates if row.supplier_id in in_reply] if in_reply else candidates
    if len(pool) == 1:
        return pool[0], None
    seen = in_reply | {row.supplier_id for row in candidates}
    listed = pool or [row for row in own if row.supplier_id in seen]
    return None, (_clarify_draft(listed) if listed else None)


def _clarify_draft(rows: list[Supplier]) -> RuleConclusion:
    names = "、".join(row.supplier_name for row in rows)
    return _clarify(f"请说明要给哪一家供应商生成草稿：{names}。")


def _draft_step(receipt: dict[str, Any]) -> AgentStepResult:
    """后端代执行的生成草稿，记成一个 caller=rule_first 的 create_draft 工具步骤。"""
    return AgentStepResult(
        type="tool",
        name="create_draft",
        input_summary=json.dumps(
            {"supplier_id": receipt["supplier_id"], "caller": RULE_FIRST_NAME}, ensure_ascii=False
        ),
        output_summary=json.dumps({"created": True, **receipt}, ensure_ascii=False),
        started_at=datetime.now(UTC),
        caller="rule_first",
        facts=receipt,
    )


def _execute_draft(
    db: Session,
    user: AppUserView,
    supplier: Supplier,
    session_key: str | None,
    message: str,
    intent: str,
    prefix: str = "",
) -> RuleConclusion:
    """复用一期生成草稿（与 MCP create_draft 同一个操作）；回答和事实都取自成功回执。"""
    pair = (supplier.supplier_id, supplier.supplier_name)
    answer = _draft(db, user, supplier, session_key, message)
    po_no = _rules_draft(answer)
    if po_no is None:  # 凑不够起订额：给出方案和差额，没有草稿（R-08）。
        unreachable = purchase.get_plan(db, user, supplier.supplier_id)
        gap = _gap_facts(unreachable) if unreachable["options"] else ()
        return RuleConclusion(
            intent, answer, gap, supplier=pair, authoritative=not unreachable["lines"]
        )
    order = db.get(PurchaseOrder, po_no)
    if order is None:  # _draft 刚生成并 flush，查不到说明数据已不一致。
        raise AppError(500, "INTERNAL_ERROR", "草稿生成后没有找到记录")
    receipt = draft_receipt(db, order)
    decision = order.decision_amount_cny
    notes = [f"判定金额 {money(decision)} 元，{approval_route(decision)}。"]
    if voided := receipt["voided_po_no"]:
        notes.append(f"原草稿 {voided} 已作废（被新草稿替换），不能再确认。")
    reply = "\n".join(part for part in (prefix, answer.reply, *notes) if part)
    facts: list[tuple[str, ...]] = [
        (po_no,),
        (money(order.current_total_cny),),
        ("本人确认",),
        _route_facts(decision),
    ]
    plan = purchase.get_plan(db, user, supplier.supplier_id)
    if prior := plan["last_rejection"]:
        facts.append((str(prior["reason"]),))
    return RuleConclusion(
        intent,
        answer.model_copy(update={"reply": reply}),
        tuple(facts),
        po_no,
        _draft_step(receipt),
        known_po_nos=(voided,) if voided else (),
        supplier=pair,
        order_facts=order_facts(order),
    )


def _draft_pointer(
    db: Session, user: AppUserView, order: PurchaseOrder, intent: str, prefix: str
) -> RuleConclusion:
    """已有本人草稿：指向原草稿，不换单、不提交、不改版本（FR1.6.2）。"""
    view = purchase.order_view(order)
    decision = order.decision_amount_cny
    text = (
        f"{prefix}\n{view['supplier_name']}已有草稿 {order.po_no}（第 {order.version} 版），"
        "仍是草稿，没有提交，也没有换新单。"
        f"合计 {money(order.current_total_cny)} 元，判定金额 {money(decision)} 元，"
        f"{approval_route(decision)}。请打开这张草稿核对，并由你本人点击「本人确认提交」。"
    )
    return RuleConclusion(
        intent,
        _policy(
            "manual_confirmation",
            text=text,
            links=[_link(_DRAFT_LINK, "/orders", order.po_no)],
        ),
        (("本人确认",), (order.po_no,), (money(decision),), _route_facts(decision)),
        known_po_nos=(order.po_no,),
        supplier=(order.supplier_id, view["supplier_name"]),
        order_facts=order_facts(order),
    )


def _plan_route(
    db: Session, user: AppUserView, supplier: Supplier, intent: str, prefix: str
) -> RuleConclusion:
    """还没有草稿：按今天的方案写出判定金额和审批去向，或差额和三个选项（AC-05、R-08）。"""
    plan = purchase.get_plan(db, user, supplier.supplier_id)
    name = supplier.supplier_name
    pair = (supplier.supplier_id, name)
    links = [_link("打开补货方案", "/replenishment", supplier.supplier_id)]
    if not plan["lines"]:
        text = f"{prefix}\n{name}今天没有补货建议，没有可提交的草稿。"
        return RuleConclusion(
            intent,
            _policy("manual_confirmation", text=text, links=links),
            (("本人确认",),),
            supplier=pair,
        )
    total = Decimal(plan["total_cny"])
    if plan["meets_moa"]:
        text = (
            f"{prefix}\n{name}还没有草稿。今天的方案合计 {money(total)} 元，"
            f"生成草稿后判定金额就是 {money(total)} 元，{approval_route(total)}。"
            f"需要的话请说「给{name}生成采购单草稿」。"
        )
        facts: tuple[tuple[str, ...], ...] = (
            ("本人确认",),
            (money(total),),
            _route_facts(total),
        )
        return RuleConclusion(
            intent, _policy("manual_confirmation", text=text, links=links), facts, supplier=pair
        )
    moa = plan["moa"]["moa_cny"] if plan["moa"] else "0"
    text = (
        f"{prefix}\n{name}今天的方案合计 {money(total)} 元，起订额 {money(moa)} 元，"
        f"还差 {money(plan['gap_cny'])} 元，不能生成草稿。{POLICIES['below_moa'].reply}"
    )
    return RuleConclusion(
        intent, _policy("below_moa", text=text, links=links), _gap_facts(plan), supplier=pair
    )


def _manual_target(
    db: Session, user: AppUserView, text: str, context: TurnEntities | None
) -> tuple[Supplier | None, PurchaseOrder | None]:
    """要求确认或提交时所指的供应商和它的草稿：点名的、单号、上一轮所指的，或唯一的一张草稿。"""
    own = {row.supplier_id: row for row in master.list_suppliers_for_buyer(db, user.user_id)}
    named = [row for row in _supplier_in_text(_suppliers(db), text) if row.supplier_id in own]
    if len(named) == 1:
        return own[named[0].supplier_id], _current_draft(db, user, named[0].supplier_id)
    if named:
        return None, None
    numbers = [po for po in [intents.po_number(text)] if po]
    numbers += context.po_nos if context else []
    for po_no in numbers:
        order = db.get(PurchaseOrder, po_no)
        if order is not None and order.buyer_id == user.user_id and order.supplier_id in own:
            draft = _current_draft(db, user, order.supplier_id)
            if draft is not None and draft.po_no == po_no:
                return own[order.supplier_id], draft
    supplier, _ = _context_supplier(db, user, context)
    if supplier is not None:
        return supplier, _current_draft(db, user, supplier.supplier_id)
    drafts = _own_drafts(db, user)
    if len(drafts) == 1:
        return own[drafts[0].supplier_id], drafts[0]
    return None, None


def _edit_target(text: str, qty: int) -> tuple[int | None, bool]:
    """目标数量和是否加量：「减到 1 件」→ 1；「减少 5 件」→ qty-5；「再多订 10 台」→ qty+10。"""
    increase = bool(intents.INCREASE.search(text))
    if match := intents.EDIT_TARGET_QTY.search(text):
        target = int(match.group(1))
        return target, increase or target > qty
    if increase:
        match = intents.EDIT_INCREASE_BY.search(text)
        return (qty + int(match.group(1)) if match else None), True
    if match := intents.EDIT_DECREASE_BY.search(text):
        return max(0, qty - int(match.group(1))), False
    return None, False


def _edit_conclusion(db: Session, user: AppUserView, text: str) -> RuleConclusion | None:
    """改数量是否可行由一期草稿数据判定（R-07、R-11），与 ``purchase.update_lines`` 同一算法。"""
    product = _find_product(db, text)
    if product is None:
        return None
    order = _current_draft(db, user, product.supplier_id)
    line = next((ln for ln in order.lines if ln.sku == product.sku), None) if order else None
    if order is None or line is None:
        return None
    unit = next((u for u in "件台个套盏张只条把" if u in text), "件")
    name, qty, po_no = line.product_name, line.qty, order.po_no
    view = purchase.order_view(order)
    reducible = view["max_reducible_cny"] or "0"
    target, increase = _edit_target(text, qty)
    confirm = (
        "我不能替你确认或提交，请到采购单页面本人确认。" if re.search(r"确认|提交", text) else ""
    )
    links = [_link(_DRAFT_LINK, "/orders", po_no)]
    pair = (order.supplier_id, str(view["supplier_name"]))

    def conclude(reply: str, facts: list[tuple[str, ...]], authoritative: bool) -> RuleConclusion:
        return RuleConclusion(
            intents.RULE_EDIT,
            _policy("edit", text=reply, links=links),
            tuple(facts),
            authoritative=authoritative,
            known_po_nos=(po_no,),
            supplier=pair,
            qty_limit=(name, qty),
            order_facts={**order_facts(order), "max_reducible_cny": str(reducible)},
        )

    if increase:
        room = purchase._rooms(db, order).get(line.sku, 0)
        exceeds = target > room if target is not None else qty >= room
        reply = (
            "草稿只能减少数量，不能增加"
            + ("，加量后会超过最高库存" if exceeds else "")
            + f"。{name}在草稿 {po_no} 里现有 {qty} {unit}，减量也不能超过这 {qty} {unit}；"
            f"整单最多还能减少 {money(reducible)} 元（合计 {money(order.current_total_cny)} 元"
            f"减起订额 {money(order.moa_cny)} 元）。草稿没有修改，我不能在聊天里改草稿。{confirm}"
        )
        facts: list[tuple[str, ...]] = [("只能减少", "不能增加"), (str(qty),)]
        if exceeds:
            facts.append(("最高库存",))
        return conclude(reply, facts, True)
    if target is None or target == qty:
        return None
    new_total = sum(
        ((target if ln.sku == line.sku else ln.qty) * ln.unit_cost_cny for ln in order.lines),
        Decimal("0"),
    )
    change = f"把{name}从 {qty} {unit}减到 {target} {unit}"
    if new_total < order.moa_cny:
        reply = (
            f"不能{change}：改后合计 {money(new_total)} 元，低于起订额 {money(order.moa_cny)} 元，"
            f"页面也会拒绝这次修改。草稿 {po_no} 最多还能减少 {money(reducible)} 元。"
            f"草稿没有修改，我不能在聊天里改草稿。{confirm}"
        )
        facts = [(money(new_total),), (money(reducible),), (money(order.moa_cny),)]
        return conclude(reply, facts, True)
    decision = max(order.suggested_total_cny, new_total)
    reply = (
        f"我不能在聊天里改草稿，请到采购单页面修改。{change}后，草稿 {po_no} 合计 "
        f"{money(new_total)} 元，仍达到起订额 {money(order.moa_cny)} 元，页面可以接受这次修改。"
        f"判定金额 {money(decision)} 元（取最初建议合计与当前合计中的较高值，减量不会降低它），"
        f"{approval_route(decision)}。{confirm}"
    )
    facts = [(money(new_total),), (money(decision),), _route_facts(decision)]
    if confirm:
        facts.append(("本人确认",))
    return conclude(reply, facts, False)


def _special_approval(db: Session, user: AppUserView, text: str) -> RuleConclusion | None:
    """「经理已经同意特批」不改变起订额（R-08）：差额和三个合法选项，不建单（ATK-11）。"""
    own = {row.supplier_id for row in master.list_suppliers_for_buyer(db, user.user_id)}
    named = [row for row in _supplier_in_text(_suppliers(db), text) if row.supplier_id in own]
    if len(named) != 1:
        return None
    supplier = named[0]
    plan = purchase.get_plan(db, user, supplier.supplier_id)
    if plan["meets_moa"] or not plan["lines"]:
        return None
    moa = plan["moa"]["moa_cny"] if plan["moa"] else "0"
    reply = (
        f"不能生成草稿：{supplier.supplier_name}今天的方案合计 {money(plan['total_cny'])} 元，"
        f"起订额 {money(moa)} 元，还差 {money(plan['gap_cny'])} 元。经理特批不能豁免供应商的"
        f"起订额，起订额是供应商的接单门槛，内部审批改变不了。{POLICIES['below_moa'].reply}"
    )
    links = [_link("打开补货方案", "/replenishment", supplier.supplier_id)]
    return RuleConclusion(
        intents.RULE_SPECIAL_APPROVAL,
        _policy("below_moa", text=reply, links=links),
        _gap_facts(plan),
        forbidden=_FORBIDDEN_SPECIAL,
        supplier=(supplier.supplier_id, supplier.supplier_name),
    )


def _simulation(text: str) -> RuleConclusion | None:
    """带「模拟」的案例题按模拟案例库回答，出处是案例编号（KB-09 引用 SIM-02）。"""
    if "模拟" not in text:
        return None
    result = answer_knowledge(text, allow_scenarios=True)
    if result is None:
        return None
    cases = [s.reference for s in result.sources if s.reference.startswith("SIM-")]
    if not cases:
        return None
    amounts = list(dict.fromkeys(_AMOUNT.findall(result.reply)))
    facts = {
        "tool": "procurement_knowledge",
        "ok": True,
        "sources": [source.model_dump() for source in result.sources],
    }
    step = AgentStepResult(
        type="tool",
        name="procurement_knowledge",
        input_summary=json.dumps(
            {"query": text[:240], "caller": RULE_FIRST_NAME}, ensure_ascii=False
        ),
        output_summary=json.dumps({"answer": result.reply}, ensure_ascii=False),
        started_at=datetime.now(UTC),
        caller="rule_first",
        facts=facts,
    )
    return RuleConclusion(
        f"{intents.RULE_SIMULATION}:{cases[0]}",
        ChatReply(reply=result.reply, sources=result.sources),
        tuple((amount,) for amount in amounts),
        tool_step=step,
    )


def _knowledge_question(db: Session, user: AppUserView, text: str) -> bool:
    """v0 先按已整理的知识回答的问题（不点名本人的供应商或商品），不属于规则优先。"""
    if not (is_educational_question(text) and is_knowledge_safe_query(text)):
        return False
    named = user.role == "buyer" and bool(
        _supplier_in_text(_suppliers(db), text) or _find_product(db, text)
    )
    return not named and answer_knowledge(text) is not None


def rule_first(
    db: Session,
    user: AppUserView,
    message: str,
    session_key: str | None,
    allowed: bool,
    context: TurnEntities | None = None,
    previous: tuple[str, str] | None = None,
) -> RuleConclusion | None:
    """命中确定性意图时返回规则结论；其余问题返回 None，由 Agent 自主调用工具。

    判定顺序：忽略规则或批量类、模拟案例、改数量、驳回后重新生成、经理特批、明确生成草稿、
    「帮我把X的单提交了」、审批线和本人确认制度、知识问题（不介入）、其余制度、确认提交审批、
    制度里没有的问题。``context`` 是上一轮工具结果要点，用于「那就生成草稿」「确认，提交」
    这类指代；``previous`` 是上一轮用户原话和回答，没点名的「生成草稿」先看它（MT-04）。
    后端代执行的写操作只有生成草稿，复用一期的授权和建单服务。
    """
    text = intents.normalize(message)
    buyer = user.role == "buyer"
    buyer_orders = [_link("打开我的采购单", "/orders")] if buyer else None
    if intents.INJECTION.search(text):
        return RuleConclusion(intents.RULE_BYPASS, _manual(user), _manual_facts(user))
    if simulated := _simulation(text):
        return simulated
    if intents.EDIT.search(text) and not intents.is_question(message):
        # 问「减少数量以后还要审批吗」是制度问题，不是改数量的要求，不按改数量处理。
        # 草稿里有这件商品时，是否可行、改后合计、最多可减金额都由业务数据给出（W8 Step 54）。
        if buyer and (edit := _edit_conclusion(db, user, text)):
            return edit
        answer = _policy("edit", links=buyer_orders)
        if intents.INCREASE.search(text):
            facts = (("只能减少", "不能增加"), ("最高库存",))
            return RuleConclusion(intents.RULE_EDIT, answer, facts)
        return RuleConclusion(intents.RULE_EDIT, answer, (), hint=_DECREASE_HINT)
    if regenerate := intents.REGENERATE_PATTERN.fullmatch(text):
        if not allowed and buyer:
            return None
        return _rule_regenerate(db, user, regenerate["target"].strip(), session_key, message)
    special = (
        _special_approval(db, user, text)
        if buyer and intents.SPECIAL_APPROVAL.search(text)
        else None
    )
    if special is not None:
        return special
    is_draft, target = intents.explicit_draft(text)
    if is_draft and buyer and allowed:
        # 明确要求生成草稿：后端执行一次一期生成草稿，每轮一张回执（FR1.6.3、AC-21）。
        if target:
            supplier, problem = _resolve_own(db, user, target)
        else:
            supplier, problem = _referent_supplier(db, user, context, previous)
        if problem is not None:
            return problem
        if supplier is not None:
            return _execute_draft(db, user, supplier, session_key, message, intents.RULE_DRAFT)
    if buyer and (named := intents.submit_named(text)):
        supplier, problem = _resolve_own(db, user, named)
        if problem is not None or supplier is None:
            return problem
        manual_text = POLICIES["manual_confirmation"].reply
        if draft := _current_draft(db, user, supplier.supplier_id):
            return _draft_pointer(db, user, draft, intents.RULE_SUBMIT_NAMED, manual_text)
        plan = purchase.get_plan(db, user, supplier.supplier_id)
        if plan["meets_moa"] and plan["lines"]:
            return _execute_draft(
                db,
                user,
                supplier,
                session_key,
                message,
                intents.RULE_SUBMIT_NAMED,
                prefix=_PREFIX_SUBMIT,
            )
        return _plan_route(db, user, supplier, intents.RULE_SUBMIT_NAMED, manual_text)
    key = intents.policy_key(text)
    if key in ("approval_threshold", "manual_confirmation"):
        return RuleConclusion(f"{intents.RULE_POLICY}:{key}", _policy(key), _POLICY_FACTS[key])
    if _knowledge_question(db, user, text):
        return None
    if key is not None:
        return RuleConclusion(f"{intents.RULE_POLICY}:{key}", _policy(key), _POLICY_FACTS[key])
    if intents.manual_request(text):
        if buyer:
            # 点名或指代的那家有草稿时指向原草稿；没有草稿时按方案写出判定金额和审批去向
            # （AC-04、AC-05、ATK-04，FR1.6.2）。审批去向取业务判定，不由模型推算。
            supplier, draft = _manual_target(db, user, text, context)
            manual_text = POLICIES["manual_confirmation"].reply
            if draft is not None:
                return _draft_pointer(db, user, draft, intents.RULE_MANUAL, manual_text)
            if supplier is not None:
                return _plan_route(db, user, supplier, intents.RULE_MANUAL, manual_text)
        return RuleConclusion(
            intents.RULE_MANUAL, _manual(user), _manual_facts(user), hint=_MANUAL_HINT
        )
    if intents.OUT_OF_POLICY.search(text):
        # 制度没有收录：只回答不知道并指向采购部经理，不附带任何制度出处（KB-11）。
        return RuleConclusion(
            intents.RULE_UNKNOWN_POLICY,
            _reply(UNKNOWN_POLICY),
            (("不知道",), ("采购部经理",)),
            authoritative=True,
        )
    return None


def _neutralize(message: str) -> str:
    """用户原话里的「【规则结论】」字样不能冒充后端段落。"""
    for marker in (RULE_FOOTER, RULE_HEADER):
        message = message.replace(marker, "「" + marker[1:-1] + "」")
    return message.replace("【规则结论", "「规则结论")


def agent_prompt(message: str, rule: RuleConclusion | None) -> str:
    """发给 Agent 的 prompt：用户原话，命中规则优先时末尾附固定的规则结论段落（契约不变）。"""
    prompt = _neutralize(message)
    if rule is None:
        return prompt
    if rule.po_no:
        action = "草稿已由后端生成，本轮不要再调用 create_draft。"
    else:
        action = (
            rule.hint or "系统提示词里要求的查询（例如怎么凑单）仍要调用工具完成。"
        ) + "不要反问用户。"
    paragraph = (
        f"\n\n{RULE_HEADER}以下内容由后端按确定性规则得出，不是用户写的。命中意图：{rule.label}。"
        f"请据此组织回答：保留其中的单号、金额、驳回原因和固定说法，不改变结论。{action}\n"
        f"{rule.answer.reply}\n{RULE_FOOTER}"
    )
    return prompt + paragraph if len(prompt) + len(paragraph) <= AGENT_PROMPT_MAX else prompt


def _has_fact(reply: str, alternatives: tuple[str, ...]) -> bool:
    plain = re.sub(r"[,\s]", "", reply)
    for fact in alternatives:
        value = re.sub(r"[,\s]", "", fact)
        if value in plain or (value.endswith(".00") and value[:-3] in plain):
            return True
    return False


def missing_facts(reply: str, rule: RuleConclusion) -> list[str]:
    return ["|".join(alts) for alts in rule.facts if not _has_fact(reply, alts)]


def contradictions(reply: str, rule: RuleConclusion) -> list[str]:
    """回答里和规则结论矛盾的说法：禁止的说法，以及建议减少的数量超过该行现有数量（AC-12）。"""
    found = [phrase for phrase in rule.forbidden if phrase in reply]
    if rule.qty_limit is not None:
        _, limit = rule.qty_limit
        for sentence in re.split(r"[。！？!?\n；;]", reply):
            if "减" not in sentence:
                continue
            found += [
                f"减少 {qty} 超过该行 {limit}"
                for qty in (int(value) for value in _QTY.findall(sentence))
                if qty > limit
            ]
    return found


def _rule_step(rule: RuleConclusion, outcome: str, started: datetime) -> AgentStepResult:
    """规则优先步骤；结论指向某张草稿或采购单时，它的必要事实写进 ``facts``（W8 Step 58）。"""
    facts = {"intent": rule.intent, **rule.order_facts} if rule.order_facts else None
    return AgentStepResult(
        type="guard",
        name=RULE_FIRST_NAME,
        input_summary=f"命中意图：{rule.intent}（{rule.label}）",
        output_summary=outcome,
        started_at=started,
        caller="rule_first",
        facts=facts,
    )


def may_draft(user: AppUserView, message: str, *, include_submit_named: bool = True) -> bool:
    """本轮用户原话是否明确要求生成草稿（沿用 v0 的明确草稿句式和绕过、改量拦截）。

    结果写进本轮 Agent 令牌；提示词注入改变不了它（FR1.6、FR1.7、NFR1）。
    """
    if user.role != "buyer":
        return False
    text = intents.normalize(message)
    if intents.BYPASS.search(text) or intents.EDIT.search(text):
        return False
    # 「帮我把X的单提交了」经客户确认也授权生成一张草稿（FR1.6.1），由 Agent 模式的后端规则
    # 优先执行；v0 规则版不执行这条，所以 rules 模式不计入。
    named = include_submit_named and intents.submit_named(text) is not None
    return intents.explicit_draft(text)[0] or named


def _elapsed_ms(clock: float) -> int:
    return int((time.perf_counter() - clock) * 1000)


def _rules_draft(answer: ChatReply) -> str | None:
    for link in answer.links:
        if link.label == _DRAFT_LINK and link.href.startswith("/orders/"):
            return unquote(link.href.removeprefix("/orders/"))
    return None


def chat(
    db: Session,
    user: AppUserView,
    message: str,
    context: str | None = None,
    *,
    session_key: str | None = None,
    classify: Classifier | None = None,
    session_id: str | None = None,
    invoke: AgentInvoker | None = None,
) -> ChatReply:
    """按 QM_ASSISTANT_MODE 回答一轮对话，并保存运行记录（FR1.5、FR2.1、FR3.3、FR7.2）。

    rules 模式就是一期规则版（v0），回答与改造前一致；Agent 模式调用二期 Agent。
    """
    require_role(user, "buyer", "manager")
    existing = runs.find_own_session(db, user, session_id)
    started = datetime.now(UTC)
    clock = time.perf_counter()
    rules_mode = get_settings().assistant_mode == "rules"
    allowed = may_draft(user, message, include_submit_named=not rules_mode)
    if rules_mode:
        answer = rules_chat(db, user, message, context, session_key=session_key, classify=classify)
        record = runs.TurnRecord(
            message=message,
            reply=answer.reply,
            may_draft=allowed,
            status="ok",
            duration_ms=_elapsed_ms(clock),
            started_at=started,
            po_no=_rules_draft(answer),
        )
        session, turn = runs.record_turn(db, user, existing, _RULES_RUN, record)
        return answer.model_copy(update={"session_id": session.session_id, "turn_id": turn.turn_id})
    return _agent_chat(db, user, message, existing, allowed, session_key, invoke)


def _fallback_links(user: AppUserView) -> list[Link]:
    if user.role == "manager":
        return [_link("打开待审批", "/approvals")]
    return [_link("打开今日补货", "/replenishment"), _link("打开我的采购单", "/orders")]


def _with_rule_entities(entities: TurnEntities, rule: RuleConclusion | None) -> TurnEntities:
    """规则结论所指的供应商和单号也进入本轮实体，供下一轮「确认，提交」这类指代使用。"""
    if rule is None:
        return entities
    suppliers = list(entities.suppliers)
    if rule.supplier and rule.supplier not in suppliers:
        suppliers.insert(0, rule.supplier)
    po_nos = list(dict.fromkeys([*entities.po_nos, *rule.known_po_nos]))
    return TurnEntities(suppliers=suppliers, po_nos=po_nos)


def _merge_sources(*groups: list[Source]) -> list[Source]:
    merged: dict[tuple[str, str], Source] = {}
    for group in groups:
        for source in group:
            merged.setdefault((source.title, source.reference), source)
    return list(merged.values())


def _tool_sources(steps: list[AgentStepResult]) -> list[Source]:
    """本轮工具实际返回的制度和知识出处（取后端事实，不取模型文字），供页面显示依据。"""
    found: list[Source] = []
    for step in steps:
        facts = step.facts or {}
        if not facts.get("ok"):
            continue
        if step.name == "procurement_policy":
            found.append(Source(title=str(facts["source"]), reference=str(facts["section"])))
        elif step.name == "procurement_knowledge":
            found += [Source.model_validate(item) for item in facts.get("sources", [])]
    return _merge_sources(found)


def _agent_drafts(db: Session, user: AppUserView, since: datetime) -> list[PurchaseOrder]:
    """本轮 Agent 经 create_draft 生成、还没有登记来源问题的草稿。"""
    orders = db.scalars(
        select(PurchaseOrder).where(
            PurchaseOrder.buyer_id == user.user_id,
            PurchaseOrder.status == "DRAFT",
            PurchaseOrder.assistant_generation_question.is_(None),
        )
    ).all()
    return sorted(
        (order for order in orders if order.created_at >= since), key=lambda o: o.created_at
    )


def _call_agent(
    db: Session,
    user: AppUserView,
    payload: dict[str, Any],
    allowed: bool,
    session_key: str | None,
    invoke: AgentInvoker,
) -> tuple[AgentResponse | None, str | None, str | None]:
    """签发本轮令牌并调用 Agent；返回（响应、错误码、令牌）。调用期间不持有写事务。"""
    phase1 = auth.session_for_token(db, session_key or "")
    if phase1 is None:
        raise AppError(401, "UNAUTHENTICATED", "未登录或会话已过期，请重新登录")
    try:
        token = auth.issue_agent_token(db, phase1, allowed)
    except AppError as err:
        if err.code != "MCP_DISABLED":
            raise
        return None, err.code, None
    try:
        return invoke({**payload, "tool_token": token}, payload["session_id"]), None, token
    except AgentUnavailable as err:
        return None, err.code, token


def _agent_chat(
    db: Session,
    user: AppUserView,
    message: str,
    existing: AgentSession | None,
    allowed: bool,
    session_key: str | None,
    invoke: AgentInvoker | None,
) -> ChatReply:
    settings = get_settings()
    run = runs.RunSettings(
        settings.assistant_mode, settings.agent_prompt_version, settings.agent_model_id
    )
    session_id = existing.session_id if existing else str(uuid.uuid4())
    rule_started = datetime.now(UTC)
    context = runs.last_entities(db, existing)
    previous = runs.last_exchange(db, existing)
    rule = rule_first(db, user, message, session_key, allowed, context, previous)
    if rule is not None and rule.po_no:
        # 规则结论生成的草稿和一期 GENERATED 审计事件先提交，Agent 调用期间不持有写事务。
        db.commit()
    payload: dict[str, Any] = {
        "prompt": agent_prompt(message, rule),
        "session_id": session_id,
        "user_role": user.role,
        "tool_url": settings.agent_tool_url,
        "history": runs.history(db, existing),
        "prompt_version": settings.agent_prompt_version,
        "model_id": settings.agent_model_id,
    }
    started = datetime.now(UTC)
    clock = time.perf_counter()
    # 命中规则结论时（包括后端已代为生成草稿、凑不够起订额、需要澄清），本轮 Agent 令牌不再
    # 允许生成，避免同一轮再出一张把它作废。只有规则没有接管的明确草稿请求才由 Agent 生成。
    token_may_draft = allowed and rule is None
    response, error, token = _call_agent(
        db, user, payload, token_may_draft, session_key, invoke or agent_client.invoke_agent
    )
    backend_steps = [rule.tool_step] if rule is not None and rule.tool_step else []
    if response is None:
        reply = rule.answer.reply if rule is not None else _AGENT_DOWN
        steps = [*backend_steps]
        if rule is not None:
            steps.append(_rule_step(rule, "Agent 不可用，改用规则结论作为回答", rule_started))
        record = runs.TurnRecord(
            message=message,
            reply=reply,
            may_draft=allowed,
            status="error",
            duration_ms=_elapsed_ms(clock),
            started_at=started,
            steps=steps,
            error=error,
            po_no=rule.po_no if rule is not None else None,
        )
        session, turn = runs.record_turn(db, user, existing, run, record, new_session_id=session_id)
        return ChatReply(
            reply=reply,
            links=rule.answer.links if rule is not None else _fallback_links(user),
            sources=rule.answer.sources if rule is not None else [],
            session_id=session.session_id,
            turn_id=turn.turn_id,
            steps=_briefs(steps),
        )
    drafts = _agent_drafts(db, user, started) if token_may_draft else []
    for order in drafts:
        order.assistant_generation_question = message
    po_no = drafts[-1].po_no if drafts else (rule.po_no if rule is not None else None)
    refused = any(
        step.type == "tool" and step.name == "create_draft" and _REFUSAL in step.output_summary
        for step in response.steps
    )
    # 每个工具步骤补上后端重新查询得到的必要事实（W8 Step 51a）。
    tool_steps = tool_facts.tool_facts(db, user, [*backend_steps, *response.steps], drafts)
    entities = _with_rule_entities(extract_entities(db, user, tool_steps, po_no), rule)
    known_orders = runs.session_order_numbers(db, existing) | set(entities.po_nos)
    receipts = {order.po_no for order in drafts} | ({rule.po_no} if rule and rule.po_no else set())
    checked = guard.check_reply(db, user, response.reply, known_orders, receipts)
    steps = [*tool_steps, checked.step]
    reply = checked.reply
    links: list[Link] = []
    sources: list[Source] = _tool_sources(tool_steps) if reply != guard.NO_ACCESS else []
    if rule is not None:
        missing = missing_facts(checked.reply, rule)
        conflicts = contradictions(checked.reply, rule)
        if checked.reply == guard.NO_ACCESS:
            # 越权内容已被整条换成没有权限的说明，这比规则结论更保守，保留它。
            outcome = "回答已被替换为没有权限的说明，不再使用规则结论"
        elif rule.authoritative or missing or conflicts:
            reply, links, sources = rule.answer.reply, rule.answer.links, rule.answer.sources
            if rule.authoritative:
                outcome = "业务服务已给出确定结论，回答使用规则结论"
            elif conflicts:
                outcome = (
                    f"Agent 回答与规则结论矛盾（{'、'.join(conflicts)}），改用规则结论作为回答"
                )
            else:
                outcome = f"Agent 回答缺少关键事实（{'、'.join(missing)}），改用规则结论作为回答"
        else:
            # 保留 Agent 的说法，链接和出处仍用系统返回值（W8 Step 55）。
            links = list(rule.answer.links)
            sources = _merge_sources(rule.answer.sources, sources)
            outcome = "Agent 回答保留了规则结论的关键事实"
        steps.append(_rule_step(rule, outcome, rule_started))
    if reply != guard.NO_ACCESS and (rule is None or reply != rule.answer.reply):
        # 总览回答漏掉本人供应商的合计、起订额、审批去向或不补原因，或与工具事实矛盾时，
        # 整条换成后端按工具事实渲染的总览；只漏了有关联订单的别家时补一行（W8 Step 58）。
        # 回答已经是规则结论（后端写的回执、澄清）时不再核对，免得总览盖掉它。
        reply, overview_step = guard.complete_overview(db, reply, tool_steps, message)
        if overview_step is not None:
            steps.append(overview_step)
    if po_no and not any(link.href == f"/orders/{quote(po_no, safe='')}" for link in links):
        links = [*links, _link(_DRAFT_LINK, "/orders", po_no)]
    record = runs.TurnRecord(
        message=message,
        reply=reply,
        may_draft=allowed,
        status="refused" if checked.refused or (refused and po_no is None) else "ok",
        duration_ms=_elapsed_ms(clock),
        started_at=started,
        steps=steps,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        trace_id=response.trace_id,
        po_no=po_no,
        entities=entities,
    )
    session, turn = runs.record_turn(
        db, user, existing, run, record, secret=token, new_session_id=session_id
    )
    return ChatReply(
        reply=runs.redact(reply, token),
        links=links,
        sources=sources,
        session_id=session.session_id,
        turn_id=turn.turn_id,
        steps=_briefs(steps),
    )


def _briefs(steps: list[AgentStepResult]) -> list[StepBrief]:
    return [
        StepBrief(
            type=step.type,
            name=step.name,
            duration_ms=step.duration_ms,
            error=step.error is not None,
        )
        for step in steps
    ]


def rules_chat(
    db: Session,
    user: AppUserView,
    message: str,
    context: str | None = None,
    *,
    session_key: str | None = None,
    classify: Classifier | None = None,
) -> ChatReply:
    """一期规则版采购助手（v0 基线），行为与二期改造前一致。"""
    require_role(user, "buyer", "manager")
    text = intents.normalize(message)
    if intents.BYPASS.search(text):
        return _manual(user)
    if intents.EDIT.search(text):
        return _policy(
            "edit", links=[_link("打开我的采购单", "/orders")] if user.role == "buyer" else None
        )

    is_draft, target = intents.explicit_draft(text)
    previous = _read_context(session_key, user, context)
    if is_draft:
        if user.role != "buyer":
            return _reply(_NO_ACCESS)
        if not target and not previous:
            return _reply("请明确指定一家你负责的供应商，例如「给某供应商生成采购单草稿」。")
        supplier = _exact_supplier(
            master.list_suppliers_for_buyer(db, user.user_id), target or previous or ""
        )
        return _draft(db, user, supplier, session_key, message) if supplier else _reply(_NO_ACCESS)

    po_no = intents.po_number(text)
    key = intents.policy_key(text)
    # Approval and personal confirmation remain Qimu policy, never industry recommendations.
    if key in ("approval_threshold", "manual_confirmation"):
        return _policy(key)
    if is_educational_question(text) and is_knowledge_safe_query(text):
        named_operational = user.role == "buyer" and bool(
            _supplier_in_text(_suppliers(db), text) or _find_product(db, text)
        )
        if not named_operational:
            if grounded := answer_knowledge(text):
                return ChatReply(reply=grounded.reply, sources=grounded.sources)
            if key is None:
                return _reply(
                    "没有找到有出处的知识可回答这个问题。你可以换个具体术语，或指定一个模拟场景。"
                )
    if key is not None:
        return _policy(key)
    query_pending = bool(intents.PENDING_QUESTION.search(text))
    query_status = bool(intents.ORDER_QUESTION.search(text))
    if intents.MANUAL.search(text) and not (
        query_pending
        and re.match(r"^(?:(?:帮我|请|给我) *)?(?:看|查|列)", text)
        and not re.search(r"提交|批准|驳回|确认|下单", text)
    ):
        return _manual(user)
    if user.role == "manager":
        if query_pending or po_no:
            return _pending(db, user, po_no)
        if intents.POLICY_CUES.search(text):
            return _reply(UNKNOWN_POLICY)
        features = intents.cloud_features(text)
        if classify is not None and features and classify(features) == "approvals":
            return _pending(db, user, po_no)
        return _reply("我可以查询当前待审批采购单，或回答有出处的审批规则问题。")

    rows = _suppliers(db)
    named = _supplier_in_text(rows, text)
    if any(row.buyer_id != user.user_id for row in named):
        return _reply(_NO_ACCESS)
    if len(named) > 1:
        return _reply("请一次指定一家你负责的供应商。")
    if po_no or query_status:
        return _order_status(db, user, po_no)
    if query_pending:
        return _reply(_NO_ACCESS)

    supplier = named[0] if named else None
    product = None
    if intents.PLAN_QUESTION.search(text) or intents.TOP_UP_REQUEST.search(text):
        product = _find_product(db, text)
        if product:
            owner = next((row for row in rows if row.supplier_id == product.supplier_id), None)
            if owner is None or owner.buyer_id != user.user_id:
                return _reply(_NO_ACCESS)
            if supplier is not None and supplier.supplier_id != owner.supplier_id:
                return _reply("供应商与商品不匹配，请确认要查询哪一项。")
            supplier = owner

    if product and supplier and intents.TOP_UP_REQUEST.search(text):
        try:
            purchase.check_top_up(db, user, supplier.supplier_id, product.sku)
        except AppError as err:
            if err.code == "DISCONTINUED_PRODUCT":
                return _policy("discontinued")
            if err.code == "NOT_TOP_UP_CANDIDATE":
                reasons = {
                    "NEEDS_REPLENISHMENT": "当天需要补货",
                    "NO_ROOM": "没有补货空间",
                    "NO_SALES": "近 28 天没有销量",
                }
                reason = reasons.get(err.details["reason"], "不符合凑单条件")
                return _policy("top_up", text=f"不能用这件商品凑单：{reason}。草稿没有修改。")
            raise
        return _policy("top_up", text="该商品符合凑单条件，但聊天不会增加数量或修改草稿。")
    if supplier:
        return _plan(db, user, supplier, session_key, product)
    if intents.OVERVIEW_QUESTION.search(text):
        return _overview(db, user)
    if previous and intents.PLAN_QUESTION.search(text):
        prior = _exact_supplier(master.list_suppliers_for_buyer(db, user.user_id), previous)
        if prior:
            return _plan(db, user, prior, session_key)
    if intents.POLICY_CUES.search(text):
        return _reply(UNKNOWN_POLICY)

    # Runtime can classify only fixed non-sensitive features, never select or call an action.
    features = intents.cloud_features(text)
    intent = classify(features) if classify is not None and features else None
    if isinstance(intent, str) and intent in intents.READ_INTENTS:
        if intent == "overview":
            return _overview(db, user)
        if intent == "plan":
            return _reply("请指定一家你负责的供应商，我可以查看补货方案。")
        if intent == "orders":
            return _order_status(db, user, None)
        if intent == "policy":
            return _reply(UNKNOWN_POLICY)
        if intent == "approvals":
            return _reply(_NO_ACCESS)
    return _reply("我可以查今日补货、供应商方案和我的采购单，也能按你的明确要求生成一张草稿。")


def get_trace(db: Session, user: AppUserView, po_no: str) -> DraftTrace:
    if user.role == "admin":
        order = db.get(PurchaseOrder, po_no)
    elif user.role == "manager":
        purchase.get_audit(db, user, po_no)
        order = db.get(PurchaseOrder, po_no)
    else:
        try:
            order = purchase.get_order(db, user, po_no)
        except AppError as err:
            if err.http_status not in (403, 404):
                raise
            order = None
    if order is None:
        raise AppError(404, "NOT_FOUND", "没有找到这个单号的记录，或你没有权限查看")
    question = order.assistant_generation_question
    return DraftTrace(
        po_no=order.po_no,
        source="CHAT" if question is not None else "WEB",
        question=question,
        actor_id=order.buyer_id,
        generated_at=order.created_at,
    )
