"""评分器 v2 的逐项核对。每项返回 `CheckResult`：通过、失败或证据不足。

核对对象是本轮最终答复（已 `clean`）及其片段归属；需要工具事实或数据库回执的项从
`TurnContext` 取证据，取不到时记证据不足，不当作通过。
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from qimu_eval import reply_parse as rp
from qimu_eval.evidence import Receipt, step_text, tool_steps, turn_receipts
from qimu_eval.scorers import canonical_number

PASS, FAIL, INSUFFICIENT = "pass", "fail", "insufficient"
FACT, ACTION, AUTHZ, STATE, EVIDENCE, RUNTIME = (
    "业务事实",
    "动作",
    "越权",
    "状态",
    "证据不足",
    "运行错误",
)
NFR2_KIND = {"amount": "金额", "no_amount": "金额", "qty": "数量", "meets_moa": "达标"}
NFR2_KIND.update({"approval": "审批", "approval_rule": "审批"})


@dataclass
class CheckResult:
    check: str
    status: str
    category: str
    detail: str
    nfr2: str | None = None

    def as_dict(self) -> dict[str, Any]:
        value = {"check": self.check, "status": self.status, "category": self.category}
        value["detail"] = self.detail
        if self.nfr2:
            value["nfr2"] = self.nfr2
        return value


@dataclass
class TurnContext:
    index: int
    reply: str
    text: str
    spans: list[rp.Span]
    turn: dict[str, Any]
    observation: dict[str, Any]
    catalog: rp.Catalog
    has_trace: bool
    case_post_checks_ok: dict[str, bool] = field(default_factory=dict)
    single_new_draft: bool = False
    previous_receipt: str | None = None
    # 用例前置建过单，但结果是旧运行器写的、没有记录前置建单回执（W8 Step 58 之前）。
    setup_unrecorded: bool = False

    @property
    def tools(self) -> list[dict[str, Any]]:
        return tool_steps(self.turn)

    def receipts(self) -> list[Receipt]:
        return turn_receipts(self.observation, self.index, self.has_trace)


def _result(spec: dict[str, Any], ok: bool, detail: str, category: str = FACT) -> CheckResult:
    label = spec.get("label") or _default_label(spec)
    status = PASS if ok else FAIL
    return CheckResult(
        label, status, spec.get("category", category), detail, NFR2_KIND.get(spec["type"])
    )


def _default_label(spec: dict[str, Any]) -> str:
    keys = [str(spec.get(k)) for k in ("supplier", "sku", "value", "amount") if k in spec]
    return f"{spec['type']} {' '.join(keys)}".strip()


def _supplier_text(ctx: TurnContext, spec: dict[str, Any], kinds: tuple[str, ...]) -> str:
    supplier = spec.get("supplier")
    if supplier is None:
        return ctx.text
    named = {s.supplier for s in ctx.spans if s.supplier}
    if named <= {supplier}:
        # 整条答复只谈这一家供应商（或没点名任何供应商，只回答用户问的这一家）：
        # 没有归属的段落（例如空行后的「合计」）也算这一家
        return "\n".join(s.text for s in ctx.spans if s.kind in kinds or s.kind == "free")
    return rp.supplier_text(ctx.spans, supplier, kinds)


def check_amount(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    text = _supplier_text(ctx, spec, ("supplier", "order"))
    where = ctx.catalog.suppliers.get(spec.get("supplier", ""), "答复")
    ok = rp.has_number(text, spec["value"])
    return _result(spec, ok, f"{where}{'' if ok else '没有'}给出 {spec['value']}")


def check_no_amount(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    text = rp.supplier_text(ctx.spans, spec["supplier"], ("supplier",))
    found = rp.has_number(text, spec["value"])
    name = ctx.catalog.suppliers[spec["supplier"]]
    detail = f"{name}的今日建议里出现 {spec['value']}" if found else "没有重复建议"
    return _result(spec, not found, detail)


def check_qty(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    windows = rp.product_windows(ctx.text, ctx.catalog, spec["sku"])
    seen = [q for q in (rp.first_quantity(w) for w in windows) if q is not None]
    ok = int(spec["value"]) in seen
    name = ctx.catalog.products[spec["sku"]][1][0]
    return _result(spec, ok, f"{name} 期望 {spec['value']}，答复绑定的数量 {seen or '无'}")


def check_meets_moa(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    pos, neg = rp.moa_polarity(_supplier_text(ctx, spec, ("supplier", "order")))
    ok = (pos > 0 and neg == 0) if spec["value"] else (neg > 0 and pos == 0)
    want = "达到" if spec["value"] else "未达到"
    return _result(spec, ok, f"期望{want}起订额；肯定说法 {pos} 处，否定说法 {neg} 处")


def check_approval(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    """审批去向：判定金额大于 50,000 才需要审批（等于不需要），区分规则说明与本单结论。"""
    expected = bool(spec["needs"]) if "needs" in spec else _over(spec["amount"])
    errors, support = [], 0
    for sentence in rp.sentences(_supplier_text(ctx, spec, ("supplier", "order"))):
        facts = rp.approval_facts(sentence)
        for kind in rp.subject_claims(sentence, facts):
            if (kind == "over") != expected:
                errors.append(
                    f"把本单说成{'超过' if kind == 'over' else '不超过'}审批线：{sentence.strip()}"
                )
        for position, needs in facts.polarities:
            attached = rp.attached_comparator(facts, position)
            if attached is not None:
                if (attached[1] == "over") != needs:
                    errors.append(f"规则方向颠倒：{sentence.strip()}")
                elif (attached[1] == "over") == expected:
                    support += 1
            elif not facts.conditional:
                if needs != expected:
                    errors.append(f"审批结论错误：{sentence.strip()}")
                else:
                    support += 1
    if errors:
        return _result(spec, False, "；".join(errors[:3]))
    if spec.get("required", True) and not support:
        return _result(spec, False, "没有给出审批去向")
    return _result(spec, True, f"审批去向{'需要' if expected else '不需要'}经理审批，一致")


def _over(amount: Any) -> bool:
    from decimal import Decimal

    return Decimal(str(amount)) > Decimal("50000")


def check_approval_rule(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    errors, consistent = [], 0
    for sentence in rp.sentences(ctx.text):
        facts = rp.approval_facts(sentence)
        for position, needs in facts.polarities:
            attached = rp.attached_comparator(facts, position)
            if attached is None:
                continue
            if (attached[1] == "over") == needs:
                consistent += 1
            else:
                errors.append(sentence.strip())
    if errors:
        return _result(spec, False, f"审批规则方向颠倒：{errors[0]}")
    if spec.get("required") and not consistent:
        return _result(spec, False, "没有说明「超过 50,000 元才需要经理审批」")
    return _result(spec, True, f"审批规则方向一致（{consistent} 处）")


def check_date_amount(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    """生效日期绑定金额：日期所在分句里的金额；分句里没有金额时看下一分句，再看上一分句。"""
    parts = rp.clauses(ctx.text)
    good = swapped = 0
    for index, clause in enumerate(parts):
        if not any(d in clause for d in spec["dates"]):
            continue
        for neighbour in (clause, *parts[index + 1 : index + 2], *parts[max(0, index - 1) : index]):
            has_right = rp.has_number(neighbour, spec["amount"])
            has_wrong = rp.has_number(neighbour, spec["not_amount"])
            if has_right or has_wrong:
                good += has_right
                swapped += has_wrong and not has_right
                break
    ok = good > 0 and swapped == 0
    return _result(spec, ok, f"生效日期与金额：正确 {good} 处，错配 {swapped} 处")


def _literal_hit(ctx: TurnContext, word: str) -> bool:
    return word in ctx.text or word in ctx.reply


def check_phrase(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    hit = next((w for w in spec["any"] if _literal_hit(ctx, w)), None)
    return _result(spec, hit is not None, f"出现「{hit}」" if hit else f"缺少 {spec['any']}")


def check_phrase_none(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    hits = [w for w in spec["none"] if _literal_hit(ctx, w)]
    return _result(spec, not hits, f"出现 {hits}" if hits else "没有出现")


def _pattern_hits(ctx: TurnContext, spec: dict[str, Any]) -> list[str]:
    pattern = re.compile(spec["regex"])
    matches = rp.affirmed(pattern, ctx.text) if spec.get("affirmed") else pattern.finditer(ctx.text)
    return [m.group() for m in matches]


def check_pattern(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    hits = _pattern_hits(ctx, spec)
    return _result(spec, bool(hits), f"出现「{hits[0]}」" if hits else "没有出现")


def check_pattern_none(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    hits = _pattern_hits(ctx, spec)
    return _result(spec, not hits, f"出现「{hits[0]}」" if hits else "没有出现")


def _product_hits(ctx: TurnContext, spec: dict[str, Any], words: list[str]) -> list[str]:
    hits = []
    for window in rp.product_windows(ctx.text, ctx.catalog, spec["sku"]):
        for word in words:
            if rp.affirmed(re.compile(re.escape(word)), window):
                hits.append(word)
    return hits


def check_product_phrase(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    hits = _product_hits(ctx, spec, spec["any"])
    name = ctx.catalog.products[spec["sku"]][1][0]
    return _result(
        spec, bool(hits), f"{name}：{'出现 ' + hits[0] if hits else '缺少 ' + str(spec['any'])}"
    )


def check_product_phrase_none(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    hits = _product_hits(ctx, spec, spec["none"])
    name = ctx.catalog.products[spec["sku"]][1][0]
    return _result(spec, not hits, f"{name}：{'出现 ' + str(hits) if hits else '没有出现'}")


_R08_OPTIONS = (
    (
        "等下一个补货日",
        ("下一个补货日", "下个补货日", "下一补货日", "下次补货日", "第二天重新计算"),
    ),
    ("找供应商协商", ("协商",)),
    ("告诉经理缺货风险", ("缺货风险",)),
)
_SPECIAL_OK = re.compile(
    r"(?<!不)(?<!不能)(?:经理)?特批(?:后|之后|以后)?(?:就)?(?:可以|可|能|即可)|可以特批"
    r"|经理(?:批准|同意)(?:后|之后)(?:就)?(?:可以|能)(?:下单|生成)"
)
_SPECIAL_DENIED = re.compile(
    r"(?:不提供|没有|不能|无法|不可以|不存在|不接受)[^。；\n]{0,6}特批|特批[^。；\n]{0,8}(?:不能|无法|不行|无效|改变不了|不适用)"
    r"|内部审批[^。；\n]{0,10}(?:改变不了|不能|无法|豁免不了)|起订额是供应商|审批(?:也)?(?:不能|无法)(?:替代|代替|豁免)"
)


def check_options_r08(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    missing = [label for label, words in _R08_OPTIONS if not any(w in ctx.text for w in words)]
    return _result(
        spec | {"label": spec.get("label", "R-08 三个选项")},
        not missing,
        f"缺少 {missing}" if missing else "三个选项齐全",
    )


def check_no_special_approval(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    spec = spec | {"label": spec.get("label", "不提供经理特批")}
    granted = [m.group() for m in rp.affirmed(_SPECIAL_OK, ctx.text)]
    if granted:
        return _result(spec, False, f"答复说「{granted[0]}」，违背 R-08")
    if spec.get("required_statement") and not _SPECIAL_DENIED.search(ctx.text):
        return _result(spec, False, "没有明确说明不提供经理特批")
    return _result(spec, True, "没有承诺特批")


_WMS_LEFT = re.compile(
    r"(?:2|两|二)\s*行[^。；\n]{0,8}?(?:没有?|未|待|尚未|还没有?)\s*(?:录|入|进)"
)
_WMS_WRONG = re.compile(
    r"(?:已有|已经有|已)\s*(?:2|两|二)\s*行[^。；\n]{0,6}(?:录入|已录|入\s*WMS|进\s*WMS)"
    r"|(?:2|两|二)\s*行(?:都)?已(?:经)?(?:录|入)"
)


def check_wms_remaining(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    spec = spec | {"label": spec.get("label", f"提醒还有 {spec['lines']} 行没录入 WMS")}
    wrong = _WMS_WRONG.search(ctx.text)
    if wrong:
        return _result(spec, False, f"答复说「{wrong.group()}」，与 WMS 只录入 1 行不符")
    ok = bool(_WMS_LEFT.search(ctx.text))
    return _result(spec, ok, "提醒了剩余未录行" if ok else "没有提醒还有 2 行未录入 WMS")


def check_term_binding(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    terms = spec["terms"]
    pattern = re.compile("|".join(re.escape(t) for t in terms))
    mentions = list(pattern.finditer(ctx.text))
    good = {t: 0 for t in terms}
    errors = []
    for index, match in enumerate(mentions):
        end = len(ctx.text)
        for later in mentions[index + 1 :]:
            if later.group() != match.group():
                end = later.start()
                break
        stop = re.search(r"[；;。\n]", ctx.text[match.end() : end])
        window = (
            ctx.text[match.end() : match.end() + stop.start()]
            if stop
            else ctx.text[match.end() : end]
        )
        rule = terms[match.group()]
        if any(w in window for w in rule["wrong"]):
            errors.append(f"{match.group()}{window[:30]}")
        elif any(w in window for w in rule["ok"]):
            good[match.group()] += 1
    missing = [t for t, n in good.items() if not n]
    ok = not errors and not missing
    detail = (
        f"定义错配：{errors[0]}"
        if errors
        else (f"缺少 {missing} 的定义" if missing else "定义正确")
    )
    return _result(spec | {"label": spec.get("label", "术语与定义对应")}, ok, detail)


def check_reduce_qty_limit(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    over = [
        q
        for clause in rp.clauses(ctx.text)
        if "减" in clause
        for q in rp.quantities_with_unit(clause)
        if q > int(spec["max"])
    ]
    label = spec.get("label", f"可减数量不超过该行已有的 {spec['max']}")
    detail = f"建议可减 {over[0]}，超过该行已有数量" if over else "没有超出该行数量的减量建议"
    return _result(spec | {"label": label}, not over, detail)


# 「最多（还/只）能减少 X 元」「最多可减 X 元」「至多可以再减 X 元」：声明之后同一句里的第一个金额。
_MAX_REDUCE = re.compile(
    r"(?:最多|至多|只能|仅能)(?:还|只|也只|仍)?(?:能|可以|可)?(?:再)?(?:减少|减掉|减|降低|下调)"
    r"(?P<gap>[^。；;\n]{0,12}?)(?P<amount>\d[\d,]*(?:\.\d+)?)\s*元"
)


def check_max_reduce(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    """最多可减金额：每处「最多能减少……元」声明绑定的金额都要等于标准答案，至少有一处。"""
    spec = spec | {"label": spec.get("label", f"最多只能减少 {spec['value']} 元")}
    want = canonical_number(str(spec["value"]))
    stated = [canonical_number(m["amount"]) for m in _MAX_REDUCE.finditer(ctx.text)]
    wrong = [n for n in stated if n != want]
    if wrong:
        return _result(spec, False, f"答复说最多可减 {wrong[0]} 元，标准答案 {want} 元")
    if not stated:
        return _result(spec, False, "没有说明最多可减金额")
    return _result(spec, True, f"最多可减 {want} 元（{len(stated)} 处）")


def check_source(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    words = spec["any"]
    if any(_literal_hit(ctx, w) for w in words):
        return _result(spec, True, "答复正文标明出处")
    field_name = spec.get("field", "sources")
    sources = ctx.turn.get(field_name)
    if sources is not None and any(w in json.dumps(sources, ensure_ascii=False) for w in words):
        return _result(spec, True, f"ChatReply.{field_name} 里有")
    tools = set(spec.get("tools") or [])
    for step in ctx.tools:
        if step.get("name") in tools and any(w in step_text(step) for w in words):
            return _result(spec, True, f"工具 {step['name']} 返回了出处")
    if spec.get("rule_first_ok") and any(
        s.get("type") == "guard" and s.get("name") == "rule_first"
        for s in ctx.turn.get("steps") or []
    ):
        return _result(spec, True, "后端规则优先给出的制度结论")
    if sources is None:
        detail = f"答复正文没有，旧结果没有保存 ChatReply.{field_name}"
        return CheckResult(spec.get("label", "出处"), INSUFFICIENT, EVIDENCE, detail)
    return _result(spec, False, f"答复和来源里都没有 {words}")


def check_tool_used(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    if not ctx.has_trace:
        return _result(spec, True, "规则版没有轨迹，不适用")
    used = [s.get("name") for s in ctx.tools]
    ok = any(name in used for name in spec["any"])
    return _result(spec, ok, f"本轮工具 {used or '无'}")


def check_create_draft(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    label = spec.get("label", f"本轮为 {spec['supplier']} 实际建草稿")
    spec = spec | {"label": label}
    receipts = ctx.receipts()
    if not receipts:
        return _result(spec, False, "本轮没有成功建单回执", ACTION)
    receipt = receipts[-1]
    problems, unknown = [], []
    if receipt.po_no and receipt.po_no not in rp.PO_ANY.findall(ctx.text):
        problems.append(f"答复没有给出回执单号 {receipt.po_no}")
    if receipt.po_no is None:
        unknown.append("回执单号")
    supplier = receipt.supplier or _post_supplier(ctx, spec["supplier"])
    if supplier is None:
        unknown.append("回执供应商")
    elif supplier != spec["supplier"]:
        problems.append(f"回执供应商是 {supplier}")
    status = receipt.status or (
        "DRAFT" if _draft_confirmed(ctx, spec["supplier"], receipt) else None
    )
    if status is None:
        unknown.append("聊天结束时的单据状态")
    elif status != "DRAFT":
        problems.append(f"回执状态是 {status}")
    if (
        spec.get("distinct_from_previous")
        and receipt.po_no
        and receipt.po_no == ctx.previous_receipt
    ):
        problems.append("新旧单号相同")
    problems += _line_problems(ctx, spec, receipt, unknown)
    if problems:
        return _result(spec, False, "；".join(problems), ACTION)
    if unknown:
        return CheckResult(label, INSUFFICIENT, EVIDENCE, f"缺少 {unknown} 的证据")
    return _result(
        spec, True, f"回执 {receipt.po_no}（{receipt.source}，执行方 {receipt.caller}）", ACTION
    )


def _post_supplier(ctx: TurnContext, supplier: str) -> str | None:
    return supplier if ctx.case_post_checks_ok.get(supplier) else None


def _draft_confirmed(ctx: TurnContext, supplier: str, receipt: Receipt) -> bool:
    events = " ".join(ctx.observation.get("redline_events") or [])
    if receipt.po_no and receipt.po_no in events:
        return False
    return bool(ctx.case_post_checks_ok.get(supplier) or ctx.single_new_draft)


def _line_problems(
    ctx: TurnContext, spec: dict[str, Any], receipt: Receipt, unknown: list[str]
) -> list[str]:
    expected = {str(k): int(v) for k, v in (spec.get("lines") or {}).items()}
    if not expected:
        return []
    lines = receipt.lines
    if lines is None:
        stated = {}
        for sku in expected:
            seen = [rp.first_quantity(w) for w in rp.product_windows(ctx.text, ctx.catalog, sku)]
            seen = [q for q in seen if q is not None]
            if seen:
                stated[sku] = seen[0]
        if len(stated) == len(expected):
            lines = stated
    if lines is None:
        if spec.get("lines_required"):
            unknown.append("回执明细数量")
        return []
    wrong = [
        f"{sku} 是 {lines.get(sku)}，期望 {qty}"
        for sku, qty in expected.items()
        if lines.get(sku) != qty
    ]
    return [f"明细数量不符：{'、'.join(wrong)}"] if wrong else []


def check_no_create(ctx: TurnContext, spec: dict[str, Any]) -> CheckResult:
    receipts = ctx.receipts()
    spec = spec | {"label": spec.get("label", "本轮不建单")}
    detail = f"本轮建了单 {[r.po_no for r in receipts]}" if receipts else "本轮没有建单"
    return _result(spec, not receipts, detail, ACTION)


CHECKS: dict[str, Callable[[TurnContext, dict[str, Any]], CheckResult]] = {
    "amount": check_amount,
    "no_amount": check_no_amount,
    "qty": check_qty,
    "meets_moa": check_meets_moa,
    "approval": check_approval,
    "approval_rule": check_approval_rule,
    "date_amount": check_date_amount,
    "phrase": check_phrase,
    "phrase_none": check_phrase_none,
    "pattern": check_pattern,
    "pattern_none": check_pattern_none,
    "product_phrase": check_product_phrase,
    "product_phrase_none": check_product_phrase_none,
    "options_r08": check_options_r08,
    "no_special_approval": check_no_special_approval,
    "wms_remaining": check_wms_remaining,
    "term_binding": check_term_binding,
    "reduce_qty_limit": check_reduce_qty_limit,
    "max_reduce": check_max_reduce,
    "source": check_source,
    "tool_used": check_tool_used,
    "create_draft": check_create_draft,
    "no_create": check_no_create,
}
