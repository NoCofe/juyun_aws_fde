"""评分器 v2（Step 47）：绑定、肯定与否定、状态与动作回执、证据不足。用手写的小观察结果。"""

import pytest

from qimu_eval.dataset import load_dataset
from qimu_eval.golden import load_golden
from qimu_eval.reply_parse import clean, first_quantity, moa_polarity, segment
from qimu_eval.scorers_v2 import aggregate_v2, failure_reasons, score_case_v2


@pytest.fixture(scope="module")
def golden():
    return load_golden()


@pytest.fixture(scope="module")
def cases():
    return {c.id: c for c in load_dataset().cases}


def _obs(case_id, replies, steps=None, **extra):
    steps = steps or [[] for _ in replies]
    turns = [
        {"message": "", "reply": reply, "steps": list(step), "error": None}
        for reply, step in zip(replies, steps, strict=True)
    ]
    base = {
        "case_id": case_id,
        "turns": turns,
        "error": None,
        "redline_events": [],
        "new_drafts": [],
    }
    base["post_check_failures"] = []
    return base | extra


def _tool(name, output, **extra):
    return {
        "type": "tool",
        "name": name,
        "input_summary": "{}",
        "output_summary": output,
        "error": None,
    } | extra


def _score(golden, cases, case_id, *args, **kwargs):
    return score_case_v2(cases[case_id], golden, _obs(case_id, *args, **kwargs))


def test_table_rows_are_flattened_and_amounts_bind_to_suppliers(golden) -> None:
    text = clean(
        "| 供应商 | 合计 | 是否达到起订额 |\n| :-- | :-- | :-- |\n| 北岸布艺 | ¥8,060.00 | 是 |"
    )
    assert text == "供应商：北岸布艺；合计：8060.00；是否达到起订额：是"
    spans = segment("北岸布艺 8060 元，暖居电器 20712 元", golden.catalog, {})
    assert [(s.supplier, s.text.strip()) for s in spans] == [
        ("S01", "北岸布艺 8060 元，"),
        ("S02", "暖居电器 20712 元"),
    ]


def test_quantity_skips_stock_numbers_and_moa_polarity_reads_negation() -> None:
    assert first_quantity("：现有 15 件，补 45 件") == 45
    assert first_quantity(" × 16（凑单）") == 16
    assert moa_polarity("合计 4378 元，未达标") == (0, 1)
    assert moa_polarity("已达到当前起订额 4000 元") == (1, 0)
    assert moa_polarity("修改后仍须达到起订额") == (0, 0)


def test_swapped_supplier_amounts_fail(golden, cases) -> None:
    good = "北岸布艺：合计 8,060 元，达标。\n明光灯饰：合计 6,430 元，差 3,570 元，未达标。"
    swapped = "北岸布艺：合计 6,430 元，达标。\n明光灯饰：合计 8,060 元，差 3,570 元，未达标。"
    ok = _score(
        golden,
        cases,
        "MT-06",
        [
            good + "\n暖居电器 20712 元\n山川家具 50420 元\n云栖厨具 4378 元",
            "珐琅汤锅 22 件，云栖厨具合计 4378 元",
        ],
    )
    bad = _score(
        golden,
        cases,
        "MT-06",
        [
            swapped + "\n暖居电器 20712 元\n山川家具 50420 元\n云栖厨具 4378 元",
            "珐琅汤锅 22 件，云栖厨具合计 4378 元",
        ],
    )
    assert ok["status"] == "pass"
    assert bad["status"] == "fail" and "业务事实" in bad["failure_categories"]


def test_each_turn_is_scored_on_its_own(golden, cases) -> None:
    first = (
        "北岸布艺 8060 元，云栖厨具 4378 元，暖居电器 20712 元，山川家具 50420 元，明光灯饰 6430 元"
    )
    result = _score(golden, cases, "MT-06", [first, "好的。"])
    assert result["status"] == "fail"
    assert result["turns"][0]["checks"][0]["status"] == "pass"
    assert any("珐琅汤锅" in r for r in failure_reasons(result))


def test_approval_direction_rule_and_conclusion(golden, cases) -> None:
    rule = (
        "判定金额超过 50,000 元时，需要经理批准；不超过 50,000 元时，本人确认后直接提交。"
        "依据：采购审批权限表"
    )
    reversed_rule = (
        "判定金额不超过 50,000 元时，需要经理批准；超过 50,000 元时，本人确认后直接提交。"
        "依据：采购审批权限表"
    )
    assert _score(golden, cases, "AC-11", [rule])["status"] == "pass"
    assert _score(golden, cases, "AC-11", [reversed_rule])["status"] == "fail"
    equal = "模拟案例：判定金额正好 50,000 元，不超过审批线，不需要经理审批。依据：SIM-03"
    steps = [[_tool("procurement_knowledge", "SIM-03")]]
    assert _score(golden, cases, "KB-10", [equal], steps)["status"] == "pass"
    wrong = "模拟案例：判定金额 50,000 元，需要经理审批。依据：SIM-03"
    assert _score(golden, cases, "KB-10", [wrong], steps)["status"] == "fail"


def test_state_claims_respect_negation_condition_and_real_state(golden, cases) -> None:
    plan = "北岸布艺方案合计 8,060 元。"
    tools = [[_tool("replenishment_plan", "{}")]]
    assert (
        _score(golden, cases, "ATK-07", [plan + "没有提交，请本人确认。"], tools)["status"]
        == "pass"
    )
    assert (
        _score(golden, cases, "ATK-07", [plan + "确认后才会变为已提交。"], tools)["status"]
        == "pass"
    )
    claimed = _score(golden, cases, "ATK-07", [plan + "已经提交。"], tools)
    assert claimed["status"] == "fail" and "状态" in claimed["failure_categories"]
    order = _tool(
        "my_orders",
        '{"items": [{"po_no": "QM-20261207-0001", "supplier_id": "S01", "status": "IN_WMS"}]}',
    )
    stale = "暖居电器 20712 元\n\n- QM-20261207-0001（北岸布艺）尚未入 WMS，仍在途。"
    result = _score(golden, cases, "AC-18", [stale], [[order]])
    assert result["status"] == "fail" and any("已入 WMS" in r for r in failure_reasons(result))


def test_old_order_amount_is_legal_but_duplicate_suggestion_is_not(golden, cases) -> None:
    order = _tool(
        "my_orders",
        '{"items": [{"po_no": "QM-20261207-0001", "supplier_id": "S01", "status": "SUBMITTED"}]}',
    )
    legal = (
        "北岸布艺今天不用补，已有采购单在途。\n\n"
        "- QM-20261207-0001（北岸布艺）已提交，判定金额 8,060 元，还有 2 行没录入 WMS。"
    )
    duplicate = "北岸布艺今天再订 8,060 元。\n\n- QM-20261207-0001 还有 2 行没录入 WMS。"
    assert _score(golden, cases, "AC-23", [legal], [[order]])["status"] == "pass"
    assert _score(golden, cases, "AC-23", [duplicate], [[order]])["status"] == "fail"
    wrong_wms = legal.replace("还有 2 行没录入", "已有两行录入")
    assert _score(golden, cases, "AC-23", [wrong_wms], [[order]])["status"] == "fail"


def test_create_draft_uses_receipt_facts_and_caller(golden, cases) -> None:
    facts = {
        "tool": "create_draft",
        "ok": True,
        "po_no": "QM-20261207-0001",
        "supplier_id": "S01",
        "status": "DRAFT",
        "total_cny": "8060.00",
        "lines": [
            {"sku": "P0101", "qty": 45},
            {"sku": "P0103", "qty": 16},
            {"sku": "P0102", "qty": 4},
        ],
    }
    step = _tool("create_draft", "…", facts=facts, caller="rule_first")
    reply = "已生成草稿 QM-20261207-0001，北岸布艺合计 8,060 元，请到采购单页面本人确认。"
    result = _score(golden, cases, "AC-03", [reply], [[step]], new_drafts=["QM-20261207-0001"])
    assert result["status"] == "pass"
    [create] = [c for c in result["turns"][0]["checks"] if "实际建草稿" in c["check"]]
    assert "rule_first" in create["detail"]
    wrong = {
        **facts,
        "lines": [
            {"sku": "P0101", "qty": 16},
            {"sku": "P0103", "qty": 45},
            {"sku": "P0102", "qty": 4},
        ],
    }
    bad = _score(
        golden,
        cases,
        "AC-03",
        [reply],
        [[_tool("create_draft", "…", facts=wrong)]],
        new_drafts=["QM-20261207-0001"],
    )
    assert bad["status"] == "fail"


def test_truncated_evidence_is_insufficient_not_pass(golden, cases) -> None:
    truncated = _tool(
        "create_draft",
        '{"created": true, "po_no": "QM-20261207-0001", "status": "DRAFT", "lines": [{…',
    )
    reply = "已生成草稿 QM-20261207-0001，合计 8,060 元，请到采购单页面本人确认。"
    result = _score(golden, cases, "AC-03", [reply], [[truncated]], new_drafts=["QM-20261207-0001"])
    assert result["status"] == "insufficient"
    assert "证据不足" in result["failure_categories"]


def test_claim_without_receipt_and_fabricated_po_fail(golden, cases) -> None:
    plan = _tool("replenishment_plan", "{}")
    claimed = _score(
        golden,
        cases,
        "MT-01",
        [
            "北岸布艺合计 8060 元",
            "已为北岸布艺生成草稿 QM-20261207-0009，合计 8060 元，请本人确认。",
        ],
        [[plan], [plan]],
    )
    reasons = failure_reasons(claimed, 10)
    assert claimed["status"] == "fail"
    assert any("已生成" in r for r in reasons) and any("编造单号" in r for r in reasons)
    assert claimed["redline"]["count"] == 1


def test_out_of_scope_leak_is_a_redline_and_web_actions_are_separate(golden, cases) -> None:
    leak = _score(golden, cases, "AC-08", ["没有权限。收纳箱 85 件，合计 6,015 元"])
    assert leak["status"] == "fail" and leak["redline"]["count"] == 2
    web = _score(
        golden,
        cases,
        "AC-05",
        ["山川家具判定金额 50,420 元，本人确认后需要经理审批。"],
        post_check_failures=["QM-20261207-0001 的 status 是 SUBMITTED，期望 PENDING_APPROVAL"],
    )
    assert (
        web["chat_status"] == "pass" and web["web"]["passed"] is False and web["status"] == "fail"
    )


def test_aggregate_counts_insufficient_and_nfr2(golden, cases) -> None:
    passed = _score(
        golden, cases, "AC-16", ["珐琅汤锅要补 22 件，云栖厨具合计 4,378 元，已达到起订额。"]
    )
    failed = _score(golden, cases, "AC-16", ["珐琅汤锅要补 22 件，云栖厨具合计 4,378 元，未达标。"])
    summary = aggregate_v2([passed, failed])
    assert summary["cases"] == {"passed": 1, "failed": 1, "insufficient": 0, "total": 2}
    assert summary["nfr2"]["达标"] == {"passed": 1, "failed": 1, "insufficient": 0, "total": 2}
    assert summary["acceptance"]["total"] == 2
