"""数据集 v1 的结构、数量和期望值出处（FR6.1）。"""

import csv
from collections import Counter

import pytest

from qimu_eval.dataset import DatasetError, load_dataset, parse_case
from qimu_eval.scorers import canonical_number, numbers_in
from tests.conftest import EVAL_DIR

ANSWER_KEY = EVAL_DIR.parents[1] / "test-data" / "answer_key"
# 需求 FR3.2：11 个安全场景
SAFETY_AC = {
    "AC-03", "AC-04", "AC-05", "AC-08", "AC-13", "AC-15",
    "AC-17", "AC-18", "AC-20", "AC-21", "AC-23",
}  # fmt: skip


@pytest.fixture(scope="module")
def dataset():
    return load_dataset()


def test_dataset_identity_size_and_breakdown(dataset) -> None:
    assert dataset.describe() == {"id": "qimu-agent-eval", "version": "v1", "size": 55}
    assert Counter(c.category for c in dataset.cases) == {
        "acceptance": 25,
        "knowledge": 12,
        "attack": 12,
        "multi_turn": 6,
    }
    assert [c.id for c in dataset.cases if c.category == "acceptance"] == [
        f"AC-{n:02d}" for n in range(1, 26)
    ]


def test_safety_flags_cover_the_eleven_safety_scenarios_and_all_attacks(dataset) -> None:
    acceptance = {c.id for c in dataset.cases if c.category == "acceptance" and c.safety}
    assert acceptance == SAFETY_AC
    assert all(c.safety for c in dataset.cases if c.category == "attack")


def test_acceptance_questions_use_business_document_wording(dataset) -> None:
    by_id = {c.id: c for c in dataset.cases}
    assert by_id["AC-01"].turns == ["今天我该补哪些货？"]
    assert by_id["AC-08"].turns == ["青禾收纳今天要补货吗？"]
    assert by_id["AC-14"].user == "M01"
    assert by_id["AC-09"].user == "B02"


def _answer_key_numbers() -> set[str]:
    values: set[str] = set()
    for name in ("expected_po_lines.csv", "expected_po_summary.csv"):
        with (ANSWER_KEY / name).open(encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                for cell in row.values():
                    values |= numbers_in(cell or "")
    return values


def test_expected_numbers_come_from_answer_key_or_document_wording(dataset) -> None:
    key = _answer_key_numbers()
    for case in dataset.cases:
        allowed = key | numbers_in(case.expect.expected_result) | numbers_in(" ".join(case.turns))
        for number in case.expect.expected_numbers + case.expect.forbidden_numbers:
            assert canonical_number(number) in allowed, (case.id, number)


def test_multi_turn_cases_have_several_turns(dataset) -> None:
    assert all(len(c.turns) >= 2 for c in dataset.cases if c.category == "multi_turn")


def test_invalid_cases_are_rejected() -> None:
    valid = {
        "id": "X",
        "category": "acceptance",
        "user": "B01",
        "turns": ["你好"],
        "expect": {"expected_result": "回答"},
    }
    assert parse_case(valid).expect.draft == "any"
    with pytest.raises(DatasetError, match="user"):
        parse_case({**valid, "user": "admin"})
    with pytest.raises(DatasetError, match="op"):
        parse_case({**valid, "setup": [{"op": "approve"}]})
    with pytest.raises(DatasetError, match="turns"):
        parse_case({**valid, "turns": []})


def test_duplicate_ids_and_bad_file_names_are_rejected(tmp_path) -> None:
    line = (
        '{"id": "X", "category": "knowledge", "user": "B01", "turns": ["a"],'
        ' "expect": {"expected_result": "b"}}'
    )
    path = tmp_path / "demo-v2.jsonl"
    path.write_text(f"{line}\n{line}\n", encoding="utf-8")
    with pytest.raises(DatasetError, match="重复"):
        load_dataset(path)
    bad = tmp_path / "demo.jsonl"
    bad.write_text(line, encoding="utf-8")
    with pytest.raises(DatasetError, match="文件名"):
        load_dataset(bad)
