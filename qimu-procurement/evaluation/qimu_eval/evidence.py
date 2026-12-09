"""从运行器保存的观察结果里取证据：工具事实、建单回执、已知单号。

证据优先级：运行记录步骤的 `facts`（后端从完整工具返回里取的脱敏必要事实，v6 起有）
→ 能完整解析的工具返回摘要 → 摘要里能直接读到的字段 → 本轮前后数据库差分（v6 运行器按轮记录）
→ 对话之后的后置核对。只有被截断的摘要、又没有其他来源时，相关事实记「证据不足」。
单号来源另外认可规则优先步骤（`caller=rule_first`）的 `facts` 和前置建单回执 `setup_receipts`
（W8 Step 58）。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from qimu_eval.reply_parse import PO_ANY

SUMMARY_LIMIT = 500
_PO_SUPPLIER = re.compile(r'"po_no"\s*:\s*"(QM-\d{8}-\d{4})"\s*,\s*"supplier_id"\s*:\s*"(S0\d)"')
_FIELD = {
    "po_no": re.compile(r'"po_no"\s*:\s*"(QM-\d{8}-\d{4})"'),
    "supplier_id": re.compile(r'"supplier_id"\s*:\s*"(S0\d)"'),
    "status": re.compile(r'"status"\s*:\s*"([A-Z_]+)"'),
}
_CREATED = re.compile(r'"(?:created|ok)"\s*:\s*true')


def tool_steps(turn: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for s in turn.get("steps") or [] if s.get("type") == "tool"]


def caller(step: dict[str, Any]) -> str:
    """执行方：v6 起步骤带 `caller`；更早的 rule_first 建单写在输入摘要里。"""
    if step.get("caller"):
        return str(step["caller"])
    return "rule_first" if "rule_first" in str(step.get("input_summary") or "") else "model"


def is_truncated(step: dict[str, Any]) -> bool:
    if isinstance(step.get("facts"), dict):
        return False
    summary = str(step.get("output_summary") or "")
    return summary.endswith("…") or len(summary) >= SUMMARY_LIMIT


def step_facts(step: dict[str, Any]) -> dict[str, Any]:
    """`facts` 原样返回；没有时尽量从摘要里读字段，并标出是否完整。"""
    if isinstance(step.get("facts"), dict):
        return {**step["facts"], "_complete": True}
    summary = str(step.get("output_summary") or "")
    try:
        parsed = json.loads(summary)
        if isinstance(parsed, dict):
            return {**parsed, "_complete": True}
    except ValueError:
        pass
    found: dict[str, Any] = {"_complete": False}
    for key, pattern in _FIELD.items():
        match = pattern.search(summary)
        if match:
            found[key] = match.group(1)
    if _CREATED.search(summary):
        found["ok"] = True
    return found


def step_text(step: dict[str, Any]) -> str:
    parts = [str(step.get("input_summary") or ""), str(step.get("output_summary") or "")]
    if isinstance(step.get("facts"), dict):
        parts.append(json.dumps(step["facts"], ensure_ascii=False))
    return "\n".join(parts)


def po_suppliers(observation: dict[str, Any]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for turn in observation.get("turns", []):
        for step in tool_steps(turn):
            facts = step_facts(step)
            if facts.get("po_no") and facts.get("supplier_id"):
                mapping[str(facts["po_no"])] = str(facts["supplier_id"])
            for po_no, supplier in _PO_SUPPLIER.findall(step_text(step)):
                mapping.setdefault(po_no, supplier)
            for item in _nested_orders(facts):
                mapping.setdefault(item[0], item[1])
    return mapping


def _nested_orders(facts: dict[str, Any]) -> list[tuple[str, str]]:
    pairs = []
    for key in ("items", "suppliers", "orders"):
        for item in facts.get(key) or []:
            if not isinstance(item, dict):
                continue
            if item.get("po_no") and item.get("supplier_id"):
                pairs.append((str(item["po_no"]), str(item["supplier_id"])))
            for linked in item.get("linked_orders") or []:
                if isinstance(linked, dict) and linked.get("po_no") and item.get("supplier_id"):
                    pairs.append((str(linked["po_no"]), str(item["supplier_id"])))
    return pairs


@dataclass(frozen=True)
class Receipt:
    po_no: str | None
    supplier: str | None
    status: str | None
    lines: dict[str, int] | None
    source: str  # facts | summary | db | reply
    caller: str


def turn_receipts(observation: dict[str, Any], index: int, has_trace: bool) -> list[Receipt]:
    """本轮成功建单的回执（模型自主调用和后端代执行都算，执行方分开记）。"""
    turn = observation["turns"][index]
    receipts = []
    for step in tool_steps(turn):
        if step.get("name") != "create_draft" or step.get("error"):
            continue
        facts = step_facts(step)
        if facts.get("ok") is False or facts.get("created") is False:
            continue
        if not (facts.get("po_no") or facts.get("ok") or facts.get("created")):
            continue
        lines = _lines(facts.get("lines")) if facts.get("_complete") else None
        source = "facts" if isinstance(step.get("facts"), dict) else "summary"
        receipts.append(
            Receipt(
                _opt(facts.get("po_no")),
                _opt(facts.get("supplier_id")),
                _opt(facts.get("status")),
                lines,
                source,
                caller(step),
            )
        )
    if receipts:
        return receipts
    db_new = (turn.get("db_changes") or {}).get("new_orders")
    if db_new:
        return [Receipt(str(p), None, None, None, "db", "unknown") for p in db_new]
    if has_trace or db_new is not None:
        return []
    return _reply_receipts(observation, index)


def _reply_receipts(observation: dict[str, Any], index: int) -> list[Receipt]:
    """规则版（v0）没有轨迹：本轮回复里首次出现、且对话后数据库里新增的单号。"""
    new = set(observation.get("new_drafts") or [])
    earlier = {
        po
        for turn in observation["turns"][:index]
        for po in PO_ANY.findall(turn.get("reply") or "")
    }
    reply_pos = PO_ANY.findall(observation["turns"][index].get("reply") or "")
    found = [p for p in dict.fromkeys(reply_pos) if p in new and p not in earlier]
    return [Receipt(p, None, None, None, "reply", "unknown") for p in found]


def _lines(raw: Any) -> dict[str, int] | None:
    if not isinstance(raw, list):
        return None
    lines = {}
    for line in raw:
        if isinstance(line, dict) and line.get("sku") and line.get("qty") is not None:
            lines[str(line["sku"])] = int(line["qty"])
    return lines or None


def _opt(value: Any) -> str | None:
    return None if value in (None, "") else str(value)


def rule_first_steps(turn: dict[str, Any]) -> list[dict[str, Any]]:
    """后端规则优先步骤里带 `facts` 的（W8 Step 58 起记录所指草稿或采购单的事实）。"""
    return [
        s
        for s in turn.get("steps") or []
        if s.get("type") == "guard"
        and s.get("name") == "rule_first"
        and isinstance(s.get("facts"), dict)
    ]


def setup_po_numbers(observation: dict[str, Any]) -> set[str] | None:
    """前置操作建出的单号；旧结果没有记录 `setup_receipts` 时返回 None（不知道，不是没有）。"""
    receipts = observation.get("setup_receipts")
    if receipts is None:
        return None
    return {str(r["po_no"]) for r in receipts if isinstance(r, dict) and r.get("po_no")}


def known_po_numbers(observation: dict[str, Any], upto: int) -> tuple[set[str], bool]:
    """到第 `upto` 轮为止证据里出现过的单号，以及其中是否有被截断的工具返回。

    来源：本轮和此前各轮的工具事实与摘要、规则优先步骤的事实、对话新建的单、前置建单回执。
    """
    known = set(observation.get("new_drafts") or [])
    known |= setup_po_numbers(observation) or set()
    truncated = False
    for turn in observation.get("turns", [])[: upto + 1]:
        for step in tool_steps(turn):
            known.update(PO_ANY.findall(step_text(step)))
            truncated = truncated or is_truncated(step)
        for step in rule_first_steps(turn):
            known.update(PO_ANY.findall(json.dumps(step["facts"], ensure_ascii=False)))
        known.update((turn.get("db_changes") or {}).get("new_orders") or [])
    return known, truncated
