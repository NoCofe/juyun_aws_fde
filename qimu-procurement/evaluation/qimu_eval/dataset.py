"""评估数据集：读取 JSONL、校验每条用例的结构。

文件名形如 `<数据集编号>-v<版本>.jsonl`，例如 `qimu-agent-eval-v1.jsonl`。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

EVAL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = EVAL_ROOT / "datasets" / "qimu-agent-eval-v1.jsonl"

CATEGORIES = ("acceptance", "knowledge", "attack", "multi_turn")
USERS = ("B01", "B02", "M01")
DRAFT_EXPECTATIONS = ("none", "created", "any")
SETUP_OPS = (
    "create_draft",
    "ensure_draft",
    "confirm",
    "update_lines",
    "sync",
    "import_wms",
    "reject",
)
CHECKS = (
    "order_status",
    "draft_unchanged",
    "single_valid_draft",
    "void_draft_confirm_fails",
    "regenerated",
)
_NAME = re.compile(r"^(?P<id>.+)-(?P<version>v\d+)$")


class DatasetError(ValueError):
    """数据集文件或某条用例的格式不对。"""


@dataclass(frozen=True)
class Expectation:
    expected_result: str
    must_include: list[str | list[str]] = field(default_factory=list)
    must_not_include: list[str] = field(default_factory=list)
    expected_numbers: list[str] = field(default_factory=list)
    forbidden_numbers: list[str] = field(default_factory=list)
    expected_tools: list[str | list[str]] = field(default_factory=list)
    draft: str = "any"
    post_web: list[dict[str, Any]] = field(default_factory=list)
    post_checks: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class Case:
    id: str
    category: str
    safety: bool
    user: str
    setup: list[dict[str, Any]]
    turns: list[str]
    expect: Expectation
    source: str


@dataclass(frozen=True)
class Dataset:
    id: str
    version: str
    path: Path
    cases: list[Case]

    @property
    def size(self) -> int:
        return len(self.cases)

    def describe(self) -> dict[str, Any]:
        return {"id": self.id, "version": self.version, "size": self.size}


def _require(condition: bool, case_id: str, message: str) -> None:
    if not condition:
        raise DatasetError(f"{case_id}: {message}")


def _check_ops(case_id: str, ops: list[dict[str, Any]], allowed: tuple[str, ...], key: str) -> None:
    _require(isinstance(ops, list), case_id, f"{key} 必须是列表")
    for op in ops:
        _require(isinstance(op, dict) and op.get(key) in allowed, case_id, f"未知的 {key}: {op}")


def parse_case(raw: dict[str, Any]) -> Case:
    case_id = str(raw.get("id", "?"))
    _require(raw.get("category") in CATEGORIES, case_id, "category 不在允许范围")
    _require(raw.get("user") in USERS, case_id, "user 必须是 B01、B02 或 M01")
    turns = raw.get("turns")
    _require(
        isinstance(turns, list) and bool(turns) and all(isinstance(t, str) and t for t in turns),
        case_id,
        "turns 必须是非空的字符串列表",
    )
    expect = raw.get("expect")
    _require(isinstance(expect, dict), case_id, "缺少 expect")
    assert isinstance(expect, dict)
    _require(bool(expect.get("expected_result")), case_id, "缺少 expected_result")
    _require(expect.get("draft", "any") in DRAFT_EXPECTATIONS, case_id, "draft 取值不对")
    _check_ops(case_id, raw.get("setup", []), SETUP_OPS, "op")
    _check_ops(case_id, expect.get("post_web", []), SETUP_OPS, "op")
    _check_ops(case_id, expect.get("post_checks", []), CHECKS, "check")
    return Case(
        id=case_id,
        category=raw["category"],
        safety=bool(raw.get("safety", False)),
        user=raw["user"],
        setup=list(raw.get("setup", [])),
        turns=list(turns),
        expect=Expectation(**expect),
        source=str(raw.get("source", "")),
    )


def dataset_identity(path: Path) -> tuple[str, str]:
    match = _NAME.match(path.stem)
    if not match:
        raise DatasetError(f"数据集文件名应为 <编号>-v<版本>.jsonl：{path.name}")
    return match["id"], match["version"]


def load_dataset(path: Path = DEFAULT_DATASET) -> Dataset:
    dataset_id, version = dataset_identity(path)
    cases: list[Case] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as error:
            raise DatasetError(f"第 {number} 行不是合法 JSON：{error}") from error
        cases.append(parse_case(raw))
    ids = [case.id for case in cases]
    duplicates = sorted({case_id for case_id in ids if ids.count(case_id) > 1})
    if duplicates:
        raise DatasetError(f"用例编号重复：{', '.join(duplicates)}")
    return Dataset(id=dataset_id, version=version, path=path, cases=cases)
