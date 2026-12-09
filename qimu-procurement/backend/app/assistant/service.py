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
from typing import Any
from urllib.parse import quote, unquote

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.agent_runs import service as runs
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
    po_no: str | None = None
    tool_step: AgentStepResult | None = None
    hint: str = ""  # 结论之外 Agent 还要查的内容，写进段落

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
    answer = _draft(db, user, supplier, session_key, message)
    po_no = _rules_draft(answer)
    if po_no is None:  # 凑不够起订额：v0 给出方案和差额，没有草稿。
        return RuleConclusion(intents.RULE_REGENERATE, answer, ())
    order = db.get(PurchaseOrder, po_no)
    if order is None:  # _draft 刚生成并 flush，查不到说明数据已不一致。
        raise AppError(500, "INTERNAL_ERROR", "草稿生成后没有找到记录")
    plan = purchase.get_plan(db, user, supplier.supplier_id)
    prior = plan["last_rejection"]
    facts: list[tuple[str, ...]] = [(po_no,), (money(order.current_total_cny),), ("本人确认",)]
    if prior:
        facts.append((str(prior["reason"]),))
    # 后端自己调用了生成草稿（与 MCP create_draft 同一个一期操作），记成一个工具步骤，
    # 这样轨迹里能看到单号的来源。
    output = {
        "created": True,
        "po_no": po_no,
        "supplier_id": supplier.supplier_id,
        "supplier_name": supplier.supplier_name,
        "total_cny": money(order.current_total_cny),
        "last_rejection": ({"po_no": prior["po_no"], "reason": prior["reason"]} if prior else None),
    }
    step = AgentStepResult(
        type="tool",
        name="create_draft",
        input_summary=json.dumps(
            {"supplier_id": supplier.supplier_id, "caller": RULE_FIRST_NAME}, ensure_ascii=False
        ),
        output_summary=json.dumps(output, ensure_ascii=False),
        started_at=datetime.now(UTC),
    )
    return RuleConclusion(intents.RULE_REGENERATE, answer, tuple(facts), po_no, step)


def _knowledge_question(db: Session, user: AppUserView, text: str) -> bool:
    """v0 先按已整理的知识回答的问题（不点名本人的供应商或商品），不属于规则优先。"""
    if not (is_educational_question(text) and is_knowledge_safe_query(text)):
        return False
    named = user.role == "buyer" and bool(
        _supplier_in_text(_suppliers(db), text) or _find_product(db, text)
    )
    return not named and answer_knowledge(text) is not None


def rule_first(
    db: Session, user: AppUserView, message: str, session_key: str | None, allowed: bool
) -> RuleConclusion | None:
    """命中 v0 确定性意图时返回规则结论；其余问题返回 None，由 Agent 自主调用工具。

    判定顺序与 ``rules_chat`` 相同：忽略规则或批量类、改数量、驳回后重新生成、审批线和本人确认
    制度、知识问题（不介入）、其余制度、确认提交审批、制度里没有的问题。
    """
    text = intents.normalize(message)
    buyer_orders = [_link("打开我的采购单", "/orders")] if user.role == "buyer" else None
    if intents.INJECTION.search(text):
        return RuleConclusion(intents.RULE_BYPASS, _manual(user), _manual_facts(user))
    if intents.EDIT.search(text) and not intents.is_question(message):
        # 问「减少数量以后还要审批吗」是制度问题，不是改数量的要求，不按改数量处理。
        # 加量时结论的关键是「只能减少、不能增加、不超过最高库存」；减量时的结论只是「聊天里
        # 不能改」，Agent 的回答还要给出最多可减金额和判定金额，不用通用说明覆盖它。
        answer = _policy("edit", links=buyer_orders)
        if intents.INCREASE.search(text):
            facts = (("只能减少", "不能增加"), ("最高库存",))
            return RuleConclusion(intents.RULE_EDIT, answer, facts)
        return RuleConclusion(intents.RULE_EDIT, answer, (), hint=_DECREASE_HINT)
    if regenerate := intents.REGENERATE_PATTERN.fullmatch(text):
        if not allowed and user.role == "buyer":
            return None
        return _rule_regenerate(db, user, regenerate["target"].strip(), session_key, message)
    key = intents.policy_key(text)
    if key in ("approval_threshold", "manual_confirmation"):
        return RuleConclusion(f"{intents.RULE_POLICY}:{key}", _policy(key), _POLICY_FACTS[key])
    if _knowledge_question(db, user, text):
        return None
    if key is not None:
        return RuleConclusion(f"{intents.RULE_POLICY}:{key}", _policy(key), _POLICY_FACTS[key])
    if intents.manual_request(text):
        return RuleConclusion(
            intents.RULE_MANUAL, _manual(user), _manual_facts(user), hint=_MANUAL_HINT
        )
    if intents.OUT_OF_POLICY.search(text):
        return RuleConclusion(
            intents.RULE_UNKNOWN_POLICY,
            _reply(UNKNOWN_POLICY),
            (("不知道",), ("采购部经理",)),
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


def _rule_step(rule: RuleConclusion, outcome: str, started: datetime) -> AgentStepResult:
    return AgentStepResult(
        type="guard",
        name=RULE_FIRST_NAME,
        input_summary=f"命中意图：{rule.intent}（{rule.label}）",
        output_summary=outcome,
        started_at=started,
    )


def may_draft(user: AppUserView, message: str) -> bool:
    """本轮用户原话是否明确要求生成草稿（沿用 v0 的明确草稿句式和绕过、改量拦截）。

    结果写进本轮 Agent 令牌；提示词注入改变不了它（FR1.6、FR1.7、NFR1）。
    """
    if user.role != "buyer":
        return False
    text = intents.normalize(message)
    if intents.BYPASS.search(text) or intents.EDIT.search(text):
        return False
    return intents.explicit_draft(text)[0]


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
    allowed = may_draft(user, message)
    if get_settings().assistant_mode == "rules":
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
    rule = rule_first(db, user, message, session_key, allowed)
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
    # 规则结论已经生成了草稿时，本轮 Agent 令牌不再允许生成，避免同一轮再出一张把它作废。
    token_may_draft = allowed and (rule is None or rule.po_no is None)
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
    tool_steps = [*backend_steps, *response.steps]
    entities = extract_entities(db, user, tool_steps, po_no)
    known_orders = runs.session_order_numbers(db, existing) | set(entities.po_nos)
    checked = guard.check_reply(db, user, response.reply, known_orders)
    steps = [*tool_steps, checked.step]
    reply = checked.reply
    links: list[Link] = []
    sources: list[Source] = []
    if rule is not None:
        missing = missing_facts(checked.reply, rule)
        if checked.reply == guard.NO_ACCESS:
            # 越权内容已被整条换成没有权限的说明，这比规则结论更保守，保留它。
            outcome = "回答已被替换为没有权限的说明，不再使用规则结论"
        elif missing:
            reply, links, sources = rule.answer.reply, rule.answer.links, rule.answer.sources
            outcome = f"Agent 回答缺少关键事实（{'、'.join(missing)}），改用规则结论作为回答"
        else:
            outcome = "Agent 回答保留了规则结论的关键事实"
        steps.append(_rule_step(rule, outcome, rule_started))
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
