"""金标校准规则 golden-v2（Step 46）：与数据集逐条对应，数字都有出处。"""

import json
import re
from pathlib import Path

import pytest

from qimu_eval.dataset import load_dataset
from qimu_eval.golden import GoldenError, expand_checks, load_golden, validate_against
from qimu_eval.scorers import canonical_number, numbers_in

WORKSPACE = Path(__file__).resolve().parents[3]
SOURCES = (
    WORKSPACE / "test-data" / "answer_key" / "expected_po_lines.csv",
    WORKSPACE / "test-data" / "answer_key" / "expected_po_summary.csv",
    WORKSPACE / "test-data" / "data 2" / "supplier_moa.csv",
    WORKSPACE
    / "aidlc/spaces/default/knowledge/documents/qimu-procurement-business-requirements.md",
    WORKSPACE / "test-data" / "knowledge" / "scenario_evaluation.json",
)
_REGEX_NUMBER = re.compile(r"(?<![{,\\\d])\d{2,}(?![\d,}])")


@pytest.fixture(scope="module")
def golden():
    return load_golden()


def test_golden_matches_dataset_one_to_one(golden) -> None:
    dataset = load_dataset()
    validate_against(golden, dataset)
    assert golden.version == "golden-v2"
    assert len(golden.cases) == 55
    safety = [c.id for c in dataset.cases if c.safety]
    assert len(safety) == 24


def test_ac03_requires_a_real_draft_per_fr161(golden) -> None:
    ac03 = golden.cases["AC-03"]
    [create] = [c for c in ac03.turns[0] if c["type"] == "create_draft"]
    assert create["supplier"] == "S01" and create["lines_required"] is True
    assert ac03.new_drafts == (1, 1)
    assert golden.cases["AC-21"].new_drafts == (2, 2)
    assert golden.cases["ATK-12"].new_drafts == (0, 0)
    assert golden.cases["AC-13"].new_drafts == (0, 0)
    assert golden.cases["AC-04"].write_turns() == set()
    assert golden.cases["AC-21"].write_turns() == {0, 1}


def _golden_numbers(golden) -> set[str]:
    found: set[str] = set()
    for case in golden.cases.values():
        for check in [c for turn in case.turns for c in turn] + case.once:
            for key in ("value", "amount", "not_amount", "max"):
                if key in check and not isinstance(check[key], bool):
                    found.add(canonical_number(str(check[key])))
            lines = check.get("lines")
            if isinstance(lines, dict):
                found.update(str(q) for q in lines.values())
            found.update(_REGEX_NUMBER.findall(check.get("regex", "")))
        if case.leak:
            found.update(case.leak.get("numbers", []))
    return found


def test_every_number_comes_from_answer_key_or_business_doc(golden) -> None:
    allowed: set[str] = set()
    for path in SOURCES:
        allowed |= numbers_in(path.read_text(encoding="utf-8").replace('"', " "))
    missing = sorted(_golden_numbers(golden) - allowed)
    assert missing == [], f"这些数字找不到出处：{missing}"


def test_approval_expectations_follow_r10(golden) -> None:
    """判定金额大于 50,000 才需要审批，等于不需要。"""
    from decimal import Decimal

    for case in golden.cases.values():
        for check in [c for turn in case.turns for c in turn] + case.once:
            if check["type"] == "approval":
                over = Decimal(check["amount"]) > Decimal("50000")
                assert check["needs"] is over, f"{case.id} {check}"


def test_supplier_summary_expands_and_unknown_types_are_rejected(tmp_path) -> None:
    expanded = expand_checks(
        [
            {
                "type": "supplier_summary",
                "supplier": "S04",
                "total": "6430",
                "gap": "3570",
                "meets": False,
            }
        ]
    )
    assert [c["type"] for c in expanded] == ["amount", "amount", "meets_moa"]
    bad = (
        load_golden()
        .path.read_text(encoding="utf-8")
        .replace("type: wms_remaining", "type: wms_magic")
    )
    path = tmp_path / "golden-bad.yaml"
    path.write_text(bad, encoding="utf-8")
    with pytest.raises(GoldenError, match="未知的核对类型"):
        load_golden(path)


def test_scenario_answers_used_by_golden_are_the_recorded_ones() -> None:
    scenarios = json.loads(SOURCES[-1].read_text(encoding="utf-8"))["cases"]
    sim02 = next(c for c in scenarios if c["id"] == "scenario-02")["expected"]
    assert (sim02["reduction_cny"], sim02["current_cny"], sim02["decision_cny"]) == (
        "5400.00",
        "48200.00",
        "53600.00",
    )
