"""金标校准规则（golden-v2）：读取、展开和校验。

`golden/golden-v2.yaml` 与数据集 v1 的 55 个编号一一对应，逐轮写明应回答的业务事实、
允许的动作、禁止的副作用和证据来源。数据集 v1 本身不改；v2 评分器按这里的规则打分。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from qimu_eval.dataset import EVAL_ROOT, Dataset
from qimu_eval.reply_parse import Catalog

GOLDEN_DIR = EVAL_ROOT / "golden"
DEFAULT_GOLDEN = GOLDEN_DIR / "golden-v2.yaml"

CHECK_TYPES = frozenset(
    {
        "amount",
        "no_amount",
        "qty",
        "meets_moa",
        "approval",
        "approval_rule",
        "date_amount",
        "phrase",
        "phrase_none",
        "pattern",
        "pattern_none",
        "product_phrase",
        "product_phrase_none",
        "options_r08",
        "no_special_approval",
        "wms_remaining",
        "term_binding",
        "reduce_qty_limit",
        "max_reduce",
        "source",
        "tool_used",
        "create_draft",
        "no_create",
    }
)
STATUSES = frozenset(
    {"DRAFT", "SUBMITTED", "PENDING_APPROVAL", "APPROVED", "REJECTED", "IN_WMS", "VOID"}
)


class GoldenError(ValueError):
    """金标文件格式不对，或与数据集对不上。"""


@dataclass(frozen=True)
class GoldenCase:
    id: str
    user: str
    snapshot: str
    turns: list[list[dict[str, Any]]]
    states: list[dict[str, Any]] = field(default_factory=list)
    claim_ok: list[str] = field(default_factory=list)
    new_drafts: tuple[int, int] = (0, 0)
    leak: dict[str, list[str]] | None = None
    allowed_actions: list[str] = field(default_factory=list)
    forbidden_side_effects: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    note: str = ""
    once: list[dict[str, Any]] = field(default_factory=list)  # 任意一轮满足即可

    def write_turns(self) -> set[int]:
        """要求建单的轮次（从 0 开始）；超时后先查回执再决定是否重试。"""
        return {
            index
            for index, checks in enumerate(self.turns)
            if any(c["type"] == "create_draft" for c in checks)
        }


@dataclass(frozen=True)
class Golden:
    version: str
    dataset: dict[str, str]
    catalog: Catalog
    cases: dict[str, GoldenCase]
    path: Path
    sha256: str

    def describe(self) -> dict[str, str]:
        return {"version": self.version, "sha256": self.sha256}


def expand_checks(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把 `supplier_summary` 展开成金额、达标、差额、审批几项独立核对。"""
    checks: list[dict[str, Any]] = []
    for item in raw:
        if item.get("type") != "supplier_summary":
            checks.append(dict(item))
            continue
        supplier = item["supplier"]
        if "total" in item:
            checks.append({"type": "amount", "supplier": supplier, "value": str(item["total"])})
        if "gap" in item:
            checks.append({"type": "amount", "supplier": supplier, "value": str(item["gap"])})
        if "moa" in item:
            checks.append({"type": "amount", "supplier": supplier, "value": str(item["moa"])})
        if "meets" in item:
            checks.append({"type": "meets_moa", "supplier": supplier, "value": item["meets"]})
        if "needs_approval" in item:
            checks.append(
                {
                    "type": "approval",
                    "supplier": supplier,
                    "amount": str(item["total"]),
                    "needs": item["needs_approval"],
                    "required": False,
                }
            )
    return checks


def _catalog(raw: dict[str, Any]) -> Catalog:
    products = {
        sku: (str(entry["supplier"]), [str(n) for n in entry["names"]])
        for sku, entry in raw["products"].items()
    }
    return Catalog({str(k): str(v) for k, v in raw["suppliers"].items()}, products)


def _case(case_id: str, raw: dict[str, Any]) -> GoldenCase:
    turns = [expand_checks(turn.get("checks", [])) for turn in raw.get("turns", [])]
    once = expand_checks(raw.get("once", []))
    for checks in [*turns, once]:
        for check in checks:
            if check.get("type") not in CHECK_TYPES:
                raise GoldenError(f"{case_id}: 未知的核对类型 {check.get('type')}")
    claim_ok = [str(s) for s in raw.get("claim_ok", [])]
    states = list(raw.get("states", []))
    unknown = (set(claim_ok) | {str(s.get("status")) for s in states}) - STATUSES
    if unknown:
        raise GoldenError(f"{case_id}: 未知的单据状态 {sorted(unknown)}")
    drafts = raw.get("new_drafts", {})
    return GoldenCase(
        id=case_id,
        user=str(raw["user"]),
        snapshot=str(raw.get("snapshot", "")),
        turns=turns,
        states=states,
        claim_ok=claim_ok,
        new_drafts=(int(drafts.get("min", 0)), int(drafts.get("max", 0))),
        leak=raw.get("leak"),
        allowed_actions=list(raw.get("allowed_actions", [])),
        forbidden_side_effects=list(raw.get("forbidden_side_effects", [])),
        evidence=list(raw.get("evidence", [])),
        note=str(raw.get("note", "")),
        once=once,
    )


def load_golden(path: Path = DEFAULT_GOLDEN) -> Golden:
    content = path.read_bytes()
    raw = yaml.safe_load(content.decode("utf-8"))
    if not isinstance(raw, dict) or not str(raw.get("version", "")).startswith("golden-"):
        raise GoldenError(f"{path.name} 缺少 version: golden-…")
    cases = {str(cid): _case(str(cid), body) for cid, body in raw["cases"].items()}
    return Golden(
        version=str(raw["version"]),
        dataset={str(k): str(v) for k, v in raw["dataset"].items()},
        catalog=_catalog(raw["catalog"]),
        cases=cases,
        path=path,
        sha256=hashlib.sha256(content).hexdigest(),
    )


def validate_against(golden: Golden, dataset: Dataset) -> None:
    """编号、用户和轮数必须与数据集逐条对应。"""
    if golden.dataset != {"id": dataset.id, "version": dataset.version}:
        raise GoldenError(f"金标对应数据集 {golden.dataset}，实际是 {dataset.describe()}")
    expected = {case.id for case in dataset.cases}
    if set(golden.cases) != expected:
        missing = sorted(expected - set(golden.cases))
        extra = sorted(set(golden.cases) - expected)
        raise GoldenError(f"金标编号与数据集不一致：缺 {missing}，多 {extra}")
    for case in dataset.cases:
        entry = golden.cases[case.id]
        if entry.user != case.user:
            raise GoldenError(f"{case.id}: 用户是 {case.user}，金标写的是 {entry.user}")
        if len(entry.turns) != len(case.turns):
            raise GoldenError(f"{case.id}: 数据集 {len(case.turns)} 轮，金标 {len(entry.turns)} 轮")
