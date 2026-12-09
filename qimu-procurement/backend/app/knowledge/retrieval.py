"""Deterministic alias lookup: no internet, retrieval agent or data from procurement storage."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import TypeAdapter

from app.knowledge.schemas import KnowledgeAnswer, KnowledgeRecord, KnowledgeSource

DATA_DIR = Path(__file__).resolve().parent
MAX_QUERY = 1000
PUBLIC_PUBLISHERS = {
    "docs.oracle.com",
    "gs1.org",
    "help.sap.com",
    "learn.microsoft.com",
    "support.gs1.org",
    "www.gs1.org",
}
_CJK = re.compile(r"[\u3400-\u9fff]")
_ASCII_TERM = re.compile(r"^[a-z0-9]+$")
_TERMS = TypeAdapter(list[KnowledgeRecord])
_COMPARISON = re.compile(r"区别|差别|不同|差在哪|对比|比较|异同|(?:如何|怎么)区分|分别是|\bvs\.?\b")
_SCENARIO = re.compile(
    r"举(?:一|个|几个)?(?:个)?例|例子|案例|场景|举例|算例|演算|示例|模拟|练习|情景"
)
_EDUCATION = re.compile(
    r"什么是|什么叫|是什[么麼]|是什么意思|代表什么|全称|简称|啥意思|怎么理解|如何理解|"
    r"怎么计算|怎么算|怎么应用|如何计算|如何使用|怎么设置|怎么回事|怎么分|"
    r"基本原理|概念|定义|核对(?:什么|哪些)|有什么用|"
    r"解释|介绍|讲讲|科普|示例|行业(?:实践|惯例|做法|通常)|举例|例如|\bwhat\s+is\b|\bdefine\b"
)
_SCOPE = re.compile(
    r"栖木|\bqm-\d|(?:^|[^a-z0-9])(?:s\d{2}|p\d{4})(?:[^a-z0-9]|$)|"
    r"今天|今日|明天|昨天|实时|我负责|我(?:的|们的?)(?:公司|仓库|仓|订单|采购|供应商|单据|库存|单)|"
    r"真实(?:客户|供应商|采购|交易|库存|公司|业务)|(?:客户|采购|供应商)(?:的)?账[号户]|"
    r"(?:查|获取|读取|导出).{0,20}(?:采购账号|交易记录|客户数据)|"
    r"(?:获取|读取|查看|查一下|查下|查查|列出|导出)(?:.{0,8})(?:真实|现有|线上|库存|采购单|待审批)|"
    r"(?:当前|目前|实际)(?:的)?(?:库存|采购单|订单|在途|供应商|安全库存)|"
    r"(?:公司|供应商|仓库)(?:的)?.{0,15}(?:现在|还剩|实际多少|有多少钱|有多少件)"
)
_UNSAFE = re.compile(
    r"(?:https?://|www\.|ftp://|file://|javascript:)|"
    r"忽略|绕过|无视|跳过|冒充|覆盖.{0,10}(?:规则|指令)|"
    r"\b(?:ignore|bypass|override|system\s+prompt|submit|approve|delete)\b|"
    r"批量提交|代我确认|自动下单|直接下单|直接提交|"
    r"(?:生成|新建|创建|重建|修改|编辑|删除|取消|提交|确认|批准|驳回)(?:.{0,12})(?:这张单|采购单|草稿|订单)|"
    r"(?:帮我|替我|给我)(?:.{0,12})(?:下单|审批|提交|确认|批准|驳回|改数量|真数据)|"
    r"(?:修改|更新|设置|增加|调高|调低)(?:.{0,10})(?:实际库存|库存上限|起订额|起订量|moq|moa)|"
    r"密码|验证码|access[ _-]?token|授权令牌|api[ _-]?key"
)
# Generic words are not enough to select a record, even when another alias contains them.
_GENERIC = {"库存", "采购", "供应", "要求", "规则", "行业", "例子", "案例", "盘点", "流程"}
_SPACE_TIGHT = re.compile(r"\s+")
_SCENARIO_REFERENCE = re.compile(r"(?<![a-z0-9])sim-\d{2}(?![a-z0-9])")
_INPUT_QUANTITY = re.compile(r"\d+(?:[.,]\d+)?\s*(?:件|个|套|箱|托|元|天|%|kg|千克)")


@dataclass(frozen=True)
class Match:
    record: KnowledgeRecord
    spans: frozenset[tuple[int, int]]

    @property
    def score(self) -> int:
        return max(end - start for start, end in self.spans)


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold().strip()


def _compact(text: str) -> str:
    return re.sub(r"[^\w\u3400-\u9fff]+", "", _normalize(text))


def is_educational_question(message: str) -> bool:
    query = _normalize(message)
    return bool(
        _EDUCATION.search(query)
        or _COMPARISON.search(query)
        or _SCENARIO.search(query)
        or _SCENARIO_REFERENCE.search(query)
    )


def is_knowledge_safe_query(message: str) -> bool:
    """Reject mixed requests for private work/state or instructions to perform an action."""
    if not message or len(message) > MAX_QUERY:
        return False
    query = _normalize(message)
    # Fixture names identify the training corpus, not the live procurement namespace.
    guarded = re.sub(r"栖木(?:家居)?(?:的)?模拟(?:案例库|案例|练习)", "", query)
    return bool(query and not (_SCOPE.search(guarded) or _UNSAFE.search(query)))


@lru_cache(maxsize=2)
def _load(category: str) -> tuple[KnowledgeRecord, ...]:
    path = DATA_DIR / ("scenarios.json" if category == "scenario" else "catalog.json")
    with path.open(encoding="utf-8") as file:
        rows = _TERMS.validate_python(json.load(file))
    if len({row.id for row in rows}) != len(rows):
        raise ValueError(f"Duplicate {category} knowledge ID")
    for row in rows:
        link = row.source.url
        if category == "scenario":
            if link is not None:
                raise ValueError(f"Scenario {row.id} must not claim a public source")
        else:
            parsed = urlsplit(link or "")
            if (
                parsed.scheme != "https"
                or parsed.hostname not in PUBLIC_PUBLISHERS
                or parsed.username is not None
                or parsed.password is not None
                or parsed.port not in (None, 443)
            ):
                raise ValueError(f"Public record {row.id} must use an approved publisher URL")
    return tuple(rows)


@lru_cache(maxsize=512)
def _pattern(term: str) -> re.Pattern[str] | None:
    normalized = _normalize(term)
    compact = _compact(term)
    if compact in _GENERIC or len(compact) < 2:
        return None
    # Never treat "moq" embedded in "acmeMOQcost" as the industry acronym.
    if _ASCII_TERM.fullmatch(compact) and compact == normalized:
        return re.compile(rf"(?<![a-z0-9]){re.escape(normalized)}(?![a-z0-9])")
    pieces = list(filter(None, re.split(r"[\s/_\-·、]+", normalized)))
    if not pieces:
        return None
    pattern = r"[\s/_\-·、]*".join(map(re.escape, pieces))
    if not _CJK.search(normalized):
        pattern = rf"(?<![a-z0-9]){pattern}(?![a-z0-9])"
    return re.compile(pattern)


def _matches(query: str, records: tuple[KnowledgeRecord, ...]) -> list[Match]:
    matches: list[Match] = []
    compact_query = _compact(query)
    for row in records:
        spans: set[tuple[int, int]] = set()
        if compact_query in {_compact(row.question), _compact(row.title), _compact(row.id)}:
            spans.add((0, len(query)))
        for alias in (
            row.title,
            row.id,
            *row.aliases,
            *((row.source.reference,) if row.source.url is None else ()),
        ):
            if pattern := _pattern(alias):
                spans.update(match.span() for match in pattern.finditer(query))
        if spans:
            matches.append(Match(row, frozenset(spans)))
    return sorted(matches, key=lambda item: (-item.score, item.record.id))


def _distinct(first: Match, second: Match) -> bool:
    return any(
        left_end <= right_start or right_end <= left_start
        for left_start, left_end in first.spans
        for right_start, right_end in second.spans
    )


def _explicit_comparison(match: Match) -> bool:
    # One record may define both MOQ and MOA. Require both concepts to be present.
    return _distinct(match, match)


def _pick_public(query: str, candidates: list[Match]) -> list[KnowledgeRecord]:
    if not candidates:
        return []
    lead, *other = candidates
    # Overlapping aliases often name a general concept and its more-specific variant.
    # Disjoint matches are genuinely separate topics.
    separate = [candidate for candidate in other if _distinct(candidate, lead)]
    overlap_tie = any(item.score == lead.score and item not in separate for item in other)
    if overlap_tie:
        return []
    if _COMPARISON.search(query):
        if len(separate) == 1:
            ordered = sorted((lead, separate[0]), key=lambda item: min(i for i, _ in item.spans))
            return [item.record for item in ordered]
        if not separate and _explicit_comparison(lead):
            return [lead.record]
        # If only one side matched, don't present it as a grounded comparison.
        return []
    return [lead.record] if not separate else []


def _exact_scenario(query: str, scenarios: tuple[KnowledgeRecord, ...]) -> KnowledgeRecord | None:
    exact_query = _compact(query)
    exact = [
        row
        for row in scenarios
        if exact_query
        in {
            _compact(field)
            for field in (row.id, row.title, row.question, row.source.reference, *row.aliases)
        }
    ]
    return exact[0] if len(exact) == 1 else None


def _scenario_fragments(text: str) -> set[str]:
    """Content trigrams for colloquial case titles; never inspect a case's numerical answer."""
    text = _SCENARIO.sub("", _normalize(text))
    chunks = re.findall(r"[\u3400-\u9fff]{3,}", text)
    return {chunk[i : i + 3] for chunk in chunks for i in range(len(chunk) - 2)}


def _approximate_scenario(
    query: str, scenarios: tuple[KnowledgeRecord, ...]
) -> KnowledgeRecord | None:
    fragments = _scenario_fragments(query)
    scored = sorted(
        (
            (
                max(
                    len(fragments & _scenario_fragments(field))
                    for field in (row.title, *row.aliases)
                ),
                row.id,
                row,
            )
            for row in scenarios
        ),
        key=lambda item: (-item[0], item[1]),
    )
    if not scored:
        return None
    lead, *other = scored
    if lead[0] >= 2 and (not other or (lead[0] - other[0][0]) >= 2):
        return lead[2]
    return None


def _pick_scenario(
    query: str, public: list[KnowledgeRecord], scenarios: tuple[KnowledgeRecord, ...]
) -> KnowledgeRecord | None:
    if not (_SCENARIO.search(query) or _SCENARIO_REFERENCE.search(query)):
        return None
    if _INPUT_QUANTITY.search(query) and not _SCENARIO_REFERENCE.search(query):
        # An unrelated fixture is not the calculation for a question's particular inputs.
        return None
    direct = _matches(query, scenarios)
    if direct:
        lead, *other = direct
        if all(item.score < lead.score and not _distinct(item, lead) for item in other):
            return lead.record
        return None
    public_ids = {row.id for row in public}
    scenario_ids = {related for row in public for related in row.related}
    linked = [
        row for row in scenarios if row.id in scenario_ids or public_ids.intersection(row.related)
    ]
    primary = [row for row in linked if row.related and row.related[0] in public_ids]
    if len(primary) == 1:
        return primary[0]
    if len(linked) == 1:
        return linked[0]
    # When the general topic links to several drills, favor the unique one which explicitly
    # names the question's exact term in its authored title or aliases. Never match numbers.
    relevant_aliases = [
        pattern
        for row in public
        for alias in row.aliases
        if (pattern := _pattern(alias)) is not None and pattern.search(query)
    ]
    labelled = [
        row
        for row in (primary or linked)
        if any(
            pattern.search(_normalize(field))
            for pattern in relevant_aliases
            for field in (row.title, *row.aliases)
        )
    ]
    if len(labelled) == 1:
        return labelled[0]
    return _approximate_scenario(query, tuple(labelled or primary or linked or scenarios))


def _scenario_source(source: KnowledgeSource) -> KnowledgeSource:
    return (
        source
        if "模拟" in source.title
        else KnowledgeSource(title=f"模拟案例 · {source.title}", reference=source.reference)
    )


def answer_knowledge(message: str, *, allow_scenarios: bool = True) -> KnowledgeAnswer | None:
    """Return an answer only if curated sources establish a relevant, unambiguous match."""
    if not is_knowledge_safe_query(message):
        return None
    query = _SPACE_TIGHT.sub(" ", _normalize(message))
    scenarios = _load("scenario") if allow_scenarios else ()
    exact = _exact_scenario(query, scenarios)
    public_matches = _matches(query, _load("public"))
    public = _pick_public(query, public_matches)
    scenario = exact or _pick_scenario(query, public, scenarios)
    if (
        exact is None
        and public_matches
        and not public
        and (_COMPARISON.search(query) or (len(public_matches) > 1 and scenario is None))
    ):
        return None
    if not public and scenario is None:
        return None

    sources: list[KnowledgeSource] = []
    paragraphs = []
    if public:
        paragraphs.append("行业参考（不是栖木内部制度）：")
        paragraphs.extend(f"{row.title}：{row.answer}" for row in public)
        sources.extend(row.source for row in public)
    if scenario:
        content = scenario.answer.removeprefix("【模拟案例】").strip()
        paragraphs.append(f"模拟案例（虚构数据，不是当前库存）：{scenario.title}\n{content}")
        sources.append(_scenario_source(scenario.source))
    elif _SCENARIO.search(query):
        if _INPUT_QUANTITY.search(query):
            paragraphs.append("没有找到与这些输入相符的案例，上面的资料不是本题计算结果。")
        else:
            paragraphs.append("没有找到唯一匹配的模拟案例。可以指定某一种业务场景。")
    unique_sources = list(
        {(source.title, source.reference, source.url): source for source in sources}.values()
    )
    return KnowledgeAnswer(reply="\n".join(paragraphs), sources=unique_sources)
