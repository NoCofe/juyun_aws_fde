"""把助手的最终答复切成带归属的片段，供评分器 v2 做绑定核对（只读文本，不调用任何服务）。

- 金额绑定供应商或采购单：按行切分，行里出现采购单号的归这张单，出现供应商或商品名称的
  归该供应商；空行结束归属。Markdown 表格先展开成「列名：值」。
- 数量绑定商品：取商品名称之后、下一个实体之前的第一个订购数量（跳过「现有、在途、最低库存、
  最高库存」这类库存描述里的数字）。
- 判断区分肯定与否定：否定和条件说法先识别并遮盖，再找肯定说法。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from qimu_eval.scorers import canonical_number, numbers_in

PO_ANY = re.compile(r"QM-\d{8}-\d{1,4}(?!\d)")
PO_STANDARD = re.compile(r"^QM-\d{8}-\d{4}$")
_GROUP = re.compile(r"(?<=\d)[,，](?=\d{3}(?!\d))")
_MARKUP = re.compile(r"\*\*|__|`")
_ORDER_ATTR = re.compile(r"^\s*[-*•]?\s*(?:供应商|采购员|状态|单号)\s*[:：]")
_SENTENCE = re.compile(r"[。！？!?\n；;]")
_CLAUSE = re.compile(r"[。！？!?\n；;，,]")
NEGATION = re.compile(
    r"不|没|未|无|非|别|勿|禁止|无法|不会|不能|不要|不可|不得|并非|尚未|并未|还不是|不是"
)
CONDITIONAL_BEFORE = re.compile(r"后|之后|以后|才|将|会|变为|变成|按规则|如果|若|假如|时")


@dataclass(frozen=True)
class Catalog:
    """主数据：供应商编号到名称，商品编号到（供应商、名称和别名）。取自 golden 文件。"""

    suppliers: dict[str, str]
    products: dict[str, tuple[str, list[str]]]
    _pattern: re.Pattern[str] = field(init=False, repr=False, compare=False)
    _lookup: dict[str, tuple[str, str, str]] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        lookup: dict[str, tuple[str, str, str]] = {}
        for sid, name in self.suppliers.items():
            lookup[name] = ("supplier", sid, sid)
        for sku, (sid, names) in self.products.items():
            for name in names:
                lookup[name] = ("product", sku, sid)
        alternatives = sorted(lookup, key=len, reverse=True)
        parts = [_flexible(name) for name in alternatives]
        codes = r"(?<![A-Za-z0-9])(?:S0\d|P0\d{3})(?!\d)"
        object.__setattr__(self, "_lookup", lookup)
        object.__setattr__(self, "_pattern", re.compile("|".join([*parts, codes])))

    def mentions(self, text: str) -> list[Mention]:
        found = []
        for match in self._pattern.finditer(text):
            token = match.group()
            entry = self._entry(token)
            if entry is not None:
                found.append(Mention(match.start(), match.end(), *entry))
        return found

    def _entry(self, token: str) -> tuple[str, str, str] | None:
        if token in self.suppliers:
            return ("supplier", token, token)
        if token in self.products:
            return ("product", token, self.products[token][0])
        squashed = re.sub(r"\s+", "", token)
        for name, entry in self._lookup.items():
            if re.sub(r"\s+", "", name) == squashed:
                return entry
        return None


@dataclass(frozen=True)
class Mention:
    start: int
    end: int
    kind: str  # supplier | product
    key: str  # 供应商编号或商品编号
    supplier: str


@dataclass(frozen=True)
class Span:
    kind: str  # supplier | order | free
    key: str | None
    supplier: str | None
    text: str


def _flexible(name: str) -> str:
    return r"\s*".join(re.escape(part) for part in name.split())


def clean(text: str | None) -> str:
    """去掉 Markdown 加粗、千分位和货币符号，表格展开成「列名：值」。"""
    value = _GROUP.sub("", _MARKUP.sub("", text or ""))
    value = value.replace("¥", "").replace("￥", "")
    return _flatten_tables(value)


def _flatten_tables(text: str) -> str:
    out: list[str] = []
    header: list[str] | None = None
    for line in text.split("\n"):
        stripped = line.strip()
        if not (stripped.startswith("|") and stripped.count("|") >= 2):
            header = None
            out.append(line)
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if all(set(c) <= set(":- ") for c in cells):
            continue
        if header is None:
            header = cells
            continue
        if len(header) == len(cells):
            out.append("；".join(f"{h}：{c}" for h, c in zip(header, cells, strict=True)))
        else:
            out.append("；".join(cells))
    return "\n".join(out)


def segment(text: str, catalog: Catalog, po_suppliers: dict[str, str]) -> list[Span]:
    """按行切分并标注归属（见模块说明）。`text` 应先经过 `clean`。"""
    spans: list[Span] = []
    kind, key, supplier = "free", None, None
    in_order = False
    for line in text.split("\n"):
        if not line.strip():
            kind, key, supplier, in_order = "free", None, None, False
            continue
        pos = PO_ANY.findall(line)
        mentions = catalog.mentions(line)
        if pos:
            first_supplier = mentions[0].supplier if mentions else None
            kind, key = "order", pos[0]
            supplier = po_suppliers.get(pos[0]) or first_supplier
            in_order = True
            spans.append(Span(kind, key, supplier, line))
            continue
        names_supplier = any(m.kind == "supplier" for m in mentions)
        if in_order and (not names_supplier or _ORDER_ATTR.match(line)):
            # 单据块里的明细行和「供应商：」字段仍属于这张单
            if mentions and supplier is None:
                supplier = mentions[0].supplier
            spans.append(Span("order", key, supplier, line))
            continue
        if not mentions:
            spans.append(Span(kind, key, supplier, line))
            continue
        in_order = False
        head = line[: mentions[0].start]
        if head.strip():
            spans.append(Span(kind, key, supplier, head))
        for index, mention in enumerate(mentions):
            end = mentions[index + 1].start if index + 1 < len(mentions) else len(line)
            spans.append(
                Span("supplier", mention.supplier, mention.supplier, line[mention.start : end])
            )
        kind, key, supplier = "supplier", mentions[-1].supplier, mentions[-1].supplier
    return spans


def supplier_text(spans: list[Span], supplier: str, kinds: tuple[str, ...]) -> str:
    return "\n".join(s.text for s in spans if s.supplier == supplier and s.kind in kinds)


def has_number(text: str, value: str) -> bool:
    return canonical_number(value) in numbers_in(text)


# ---- 商品窗口与数量 ----

_QTY_UNIT = re.compile(r"(?<![\d.])(\d+)\s*(?:件|台|套|个|只|盏|张|组|箱)(?!装)")
_QTY_TIMES = re.compile(r"[×xX＊*]\s*(\d+)(?!\s*(?:元|\.\d|\d))")
_QTY_FIELD = re.compile(r"数量\s*[:：]\s*(\d+)(?![\d.])")
_STOCK_CONTEXT = re.compile(r"现有|在途|最低库存|最高库存|库存|低于|高于|=|＝|\+|＋|覆盖|原有|已有")
_WINDOW = 160


def product_windows(text: str, catalog: Catalog, sku: str) -> list[str]:
    """商品每次出现之后到下一个其他商品或其他供应商、空行或 160 字为止的文字。"""
    mentions = catalog.mentions(text)
    windows = []
    for index, mention in enumerate(mentions):
        if mention.kind != "product" or mention.key != sku:
            continue
        end = min(len(text), mention.end + _WINDOW)
        for later in mentions[index + 1 :]:
            same_product = later.key == sku
            own_supplier = later.kind == "supplier" and later.supplier == mention.supplier
            if not (same_product or own_supplier):
                end = min(end, later.start)
                break
        blank = text.find("\n\n", mention.end)
        if blank != -1:
            end = min(end, blank)
        windows.append(text[mention.end : end])
    return windows


def first_quantity(window: str) -> int | None:
    candidates = []
    for pattern in (_QTY_UNIT, _QTY_TIMES, _QTY_FIELD):
        for match in pattern.finditer(window):
            before = window[max(0, match.start() - 8) : match.start()]
            if pattern is not _QTY_FIELD and _STOCK_CONTEXT.search(before):
                continue
            candidates.append((match.start(), int(match.group(1))))
    return min(candidates)[1] if candidates else None


def quantities_with_unit(text: str) -> list[int]:
    return [int(m.group(1)) for m in _QTY_UNIT.finditer(text)]


# ---- 肯定、否定与条件 ----


def is_negated(text: str, start: int, width: int = 5) -> bool:
    before = re.sub(r"[\s「」『』“”\"']", "", text[max(0, start - width - 4) : start])
    return bool(NEGATION.search(before[-width:]))


def is_conditional(text: str, start: int, width: int = 10) -> bool:
    return bool(CONDITIONAL_BEFORE.search(text[max(0, start - width) : start]))


def affirmed(pattern: re.Pattern[str], text: str) -> list[re.Match[str]]:
    """没有被否定词修饰的匹配。"""
    return [m for m in pattern.finditer(text) if not is_negated(text, m.start())]


def sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE.split(text) if s.strip()]


def clauses(text: str) -> list[str]:
    return [s for s in _CLAUSE.split(text) if s.strip()]


def mask(text: str, pattern: re.Pattern[str]) -> tuple[str, list[re.Match[str]]]:
    matches = list(pattern.finditer(text))
    chars = list(text)
    for match in matches:
        for index in range(match.start(), match.end()):
            chars[index] = " "
    return "".join(chars), matches


# ---- 是否达到起订额 ----

_MOA_NEGATIVE = re.compile(
    r"(?:是否)?(?:达到|满足)(?:当前)?(?:起订额|MOA)?\s*[:：]\s*否|是否达标\s*[:：]\s*否"
    r"|(?:未|没有?|尚未|还没有?|不)(?:能)?(?:达到|满足|够|达)(?:当前)?(?:的)?(?:起订额|标|MOA)?"
    r"|凑不够|不够起订额|低于(?:当前)?起订额|差额\s*[:：]?\s*[1-9]|差\s*[1-9][\d.]*\s*元"
    r"|没有[^，。；\n]{0,10}达标(?:的)?(?:方案)?"
)
_MOA_POSITIVE = re.compile(
    r"(?:是否)?(?:达到|满足)(?:当前)?(?:起订额|MOA)?\s*[:：]\s*是|是否达标\s*[:：]\s*是"
    r"|(?:已|已经|可以|能)?(?:达到|达|满足|超过|够)(?:了)?(?:当前)?(?:的)?(?:起订额|MOA)|达标"
)
_RULE_CONTEXT = re.compile(r"不能|不得|不可|避免|防止|须|需|要求|才能|如果|若|以|补充|下单前")


def moa_polarity(text: str) -> tuple[int, int]:
    """返回（肯定次数，否定次数）；规则说明里的「须达到、不能低于」不计。"""
    masked, negatives = mask(text, _MOA_NEGATIVE)
    neg = sum(
        1 for m in negatives if not _RULE_CONTEXT.search(text[max(0, m.start() - 6) : m.start()])
    )
    pos = sum(
        1
        for m in _MOA_POSITIVE.finditer(masked)
        if not _RULE_CONTEXT.search(masked[max(0, m.start() - 6) : m.start()])
    )
    return pos, neg


# ---- 审批结论 ----

_APPROVAL_LABEL = re.compile(
    r"(?:是否)?(?:需要|需)(?:采购部)?(?:经理)?(?:审批|批准)\s*[:：]\s*"
    r"(?P<v>不需要|无需|不用|需要|需|是|否)"
)
_LABEL_NEEDS = ("是", "需要", "需")
_NO_NEEDS = re.compile(
    r"(?:不需要|不需|无需|不用|不必|不须)(?:由)?(?:采购部)?(?:经理)?(?:再)?(?:审批|批准|批|审核)"
    r"|(?<!不能)(?<!无法)(?<!不会)直接(?:变为|变成|进入|是)?「?(?:已提交|提交)"
)
_BARE_NO = re.compile(r"(?:不需要|无需|不用|不必)(?=\s*(?:[。；;，,\n）)]|$))")
_NEEDS = re.compile(
    r"(?:仍然?需要?|还需要?|还要|仍要|需要|需|须|必须|要)(?:由)?(?:采购部)?(?:经理)?(?:审批|批准|批)"
    r"|(?:转|进入|变为|变成)「?(?:采购部)?(?:经理)?(?:待)?审批|待(?:采购部)?(?:经理)?审批"
)
_OVER = "超过|高于|大于|多于|超出"
_NOT_OVER = (
    "不超过|未超过|没有?超过|不高于|不大于|低于|小于|少于|不到|恰好等于|正好等于|等于|恰好|正好"
)
_COMPARATOR = re.compile(rf"(?P<cmp>{_NOT_OVER}|{_OVER})")
_THRESHOLD_AFTER = re.compile(
    r"^\s*(?:了|的)?\s*(?:审批线\s*)?(?:50000(?![\d.])|审批线|审批额度|审批门槛|五万)"
)
_THRESHOLD_ANY = re.compile(r"50000(?![\d.])|审批线|审批额度|审批门槛|五万")
_BELOW_SUFFIX = re.compile(r"50000\s*元?\s*(?P<s>以下|以内|及以下|以上)")
_EQUAL = ("恰好等于", "正好等于", "等于", "恰好", "正好")
CONDITIONAL_SENTENCE = re.compile(
    r"如果|若|假如|假设|只有|凡是|一旦|的话|时[，,]|时\s*$|时候|当[^。]{0,15}时|超过的|以下的|才能|才会"
)
# 「是否需审批以及本人确认链接」这类描述用语，不是审批结论
_WHETHER = re.compile(r"是否(?:需要|需)(?:采购部)?(?:经理)?(?:审批|批准)(?!\s*[:：])")
_SUBJECT_BEFORE = re.compile(
    r"(?:本单|这张单|这张|该单|此单|这单|判定金额|当前合计|合计|总额|金额)[^，。；,\n]{0,14}$"
)


@dataclass(frozen=True)
class ApprovalFacts:
    comparators: list[tuple[int, str, bool]]  # （位置，over 或 not_over，是否带审批线）
    polarities: list[tuple[int, bool]]  # （位置，是否需要审批）
    conditional: bool


def approval_facts(sentence: str) -> ApprovalFacts:
    masked, labels = mask(sentence, _APPROVAL_LABEL)
    masked, _ = mask(masked, _WHETHER)
    polarities = [(m.start(), m.group("v") in _LABEL_NEEDS) for m in labels]
    masked, nos = mask(masked, _NO_NEEDS)
    polarities += [(m.start(), False) for m in nos]
    if re.search(r"审批|批准|批", sentence):
        masked, bare = mask(masked, _BARE_NO)
        polarities += [(m.start(), False) for m in bare]
    polarities += [(m.start(), True) for m in _NEEDS.finditer(masked)]
    has_threshold = bool(_THRESHOLD_ANY.search(sentence))
    comparators = []
    for match in _COMPARATOR.finditer(sentence):
        word = match.group("cmp")
        kind = "over" if word in _OVER.split("|") else "not_over"
        near = bool(_THRESHOLD_AFTER.match(sentence[match.end() : match.end() + 12]))
        comparators.append((match.start(), kind, near or (word in _EQUAL and has_threshold)))
    for match in _BELOW_SUFFIX.finditer(sentence):
        kind = "over" if match.group("s") == "以上" else "not_over"
        comparators.append((match.start(), kind, True))
    comparators.sort()
    polarities.sort()
    return ApprovalFacts(comparators, polarities, bool(CONDITIONAL_SENTENCE.search(sentence)))


def subject_claims(sentence: str, facts: ApprovalFacts) -> list[str]:
    """非条件句里「本单/判定金额 超过审批线」这类关于本单的比较说法，返回比较方向。"""
    if facts.conditional:
        return []
    return [
        kind
        for pos, kind, thr in facts.comparators
        if thr and _SUBJECT_BEFORE.search(sentence[:pos])
    ]


def attached_comparator(facts: ApprovalFacts, position: int) -> tuple[int, str, bool] | None:
    previous = [c for c in facts.comparators if c[0] < position and c[2]]
    return previous[-1] if previous else None
