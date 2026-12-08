"""Use Phase 1 as the authority for numbers, order changes and access scope."""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.assistant import intents
from app.assistant.policy import POLICIES, UNKNOWN_POLICY, money
from app.assistant.schemas import ChatReply, DraftTrace, Link, Source
from app.core.errors import AppError
from app.engine.rules import BUSINESS_TZ
from app.identity.service import AppUserView, require_role
from app.knowledge import answer_knowledge, is_educational_question, is_knowledge_safe_query
from app.masterdata import service as master
from app.masterdata.models import Product, Supplier
from app.purchase import service as purchase
from app.purchase.models import PurchaseOrder

Classifier = Callable[[str], str | None]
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
        links=[_link("打开采购单草稿", "/orders", order.po_no)],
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


def chat(
    db: Session,
    user: AppUserView,
    message: str,
    context: str | None = None,
    *,
    session_key: str | None = None,
    classify: Classifier | None = None,
) -> ChatReply:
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
