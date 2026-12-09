"""Recompute scenario outcomes and check runtime cards against their fixtures."""

from __future__ import annotations

import json
import unittest
from datetime import date
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
RUNTIME = ROOT / "qimu-procurement/backend/app/knowledge/scenarios.json"
APPROVAL_THRESHOLD_CNY = Decimal("50000.00")  # Current approved Qimu R-10; not a simulation input.


def money(value):
    return str(Decimal(value).quantize(Decimal("0.01")))


def wms_dedupe(args):
    matched = {
        line["sku"] for line in args["wms"] if line["external_ref"] == args["po_no"]
    }
    counted_internal = {"SUBMITTED", "PENDING_APPROVAL", "APPROVED"}
    positions = {}
    replenish = []
    unmatched = 0
    for line in args["lines"]:
        sku = line["sku"]
        wms_open = sum(item["qty"] for item in args["wms"] if item["sku"] == sku)
        counted_po = (
            line["qty"] if sku not in matched and args["status"] in counted_internal else 0
        )
        unmatched += sku not in matched
        positions[sku] = line["on_hand"] + wms_open + counted_po
        if positions[sku] <= line["minimum"]:
            replenish.append(sku)
    state = args["status"]
    if unmatched == 0 and state in {"SUBMITTED", "APPROVED"}:
        state = "IN_WMS"
    return {
        "effective_stock": positions,
        "replenish": replenish,
        "unmatched_lines": unmatched,
        "status": state,
    }


def approval(args):
    if "suggested_cny" in args:
        suggested = Decimal(args["suggested_cny"])
    else:
        suggested = args["quantity"] * Decimal(args["original_unit_price_cny"])
    reduction = args["reduced_qty"] * Decimal(args["unit_price_cny"])
    current = suggested - reduction
    decision = max(suggested, current)
    meets_moa = current >= Decimal(args["minimum_order_cny"])
    if not meets_moa:
        state = "REJECTED_MODIFICATION"
    elif decision > APPROVAL_THRESHOLD_CNY:
        state = "PENDING_APPROVAL"
    else:
        state = "SUBMITTED"
    return {
        "reduction_cny": money(reduction),
        "current_cny": money(current),
        "decision_cny": money(decision),
        "meets_moa": meets_moa,
        "state_after_buyer_confirmation": state,
    }


def minimums(args):
    total = args["qty"] * Decimal(args["unit_price_cny"])
    moa = Decimal(args["moa_cny"])
    return {
        "order_amount_cny": money(total),
        "meets_moq": args["qty"] >= args["moq"],
        "meets_moa": total >= moa,
        "moa_gap_cny": money(max(Decimal(0), moa - total)),
    }


def top_up(args):
    total = Decimal(args["base_cny"])
    moa = Decimal(args["moa_cny"])
    initial_gap = moa - total
    added_qty = []
    remaining_gap_after_first = None
    for item in args["eligible_ranked_candidates"]:
        remaining_gap = moa - total
        if remaining_gap <= 0:
            break
        unit_price = Decimal(item["unit_price_cny"])
        required = (remaining_gap / unit_price).to_integral_value(rounding=ROUND_CEILING)
        qty = min(int(required), item["capacity"])
        added_qty.append(qty)
        total += qty * unit_price
        if remaining_gap_after_first is None:
            remaining_gap_after_first = money(max(Decimal(0), moa - total))
    return {
        "initial_gap_cny": money(initial_gap),
        "added_qty": added_qty,
        "remaining_gap_after_first_cny": remaining_gap_after_first,
        "final_cny": money(total),
        "meets_moa": total >= moa,
    }


def partial_receipt(args):
    rejected = args["arrived"] - args["accepted"]
    if rejected != args["damaged"]:
        raise ValueError("Fixture must account for all not-accepted units.")
    return {
        "not_arrived": args["ordered"] - args["arrived"],
        "awaiting_disposition": rejected,
        "outstanding_against_accepted": args["ordered"] - args["accepted"],
    }


def three_way_match(args):
    if not 0 <= args["accepted"] <= args["ordered"]:
        raise ValueError("Fixture assumes no overreceipt.")
    invoice = args["invoiced"] * Decimal(args["invoice_unit_cny"])
    accepted = args["accepted"] * Decimal(args["po_unit_cny"])
    return {
        "invoice_cny": money(invoice),
        "accepted_cny": money(accepted),
        "excess_qty": args["invoiced"] - args["accepted"],
        "difference_cny": money(invoice - accepted),
    }


def case_multiple(args):
    multiple = args["units_per_box"]
    required = (args["requested"] + multiple - 1) // multiple
    fits = args["cap"] // multiple
    return {
        "boxes_required": required,
        "req_rounded_qty": required * multiple,
        "boxes_that_fit": fits,
        "max_whole_qty": fits * multiple,
        "shortfall_at_cap": max(0, args["requested"] - fits * multiple),
        "possible": fits >= required,
    }


def pallet_units(args):
    boxes = args["boxes_by_pallet"]
    units = [n * args["units_per_box"] for n in boxes]
    return {
        "units_by_pallet": units,
        "box_total": sum(boxes),
        "unit_total": sum(units),
        "distinct_logistics_units": len(boxes),
    }


def reorder_point(args):
    daily = args["daily_demand"]
    buffer = args["safety_stock"]
    before = daily * args["lead_days_before"] + buffer
    after = daily * args["lead_days_after"] + buffer
    return {"reorder_before": before, "reorder_after": after, "increase": after - before}


def cycle_count(args):
    physical = args["on_shelf"] + args["staged_not_posted"]
    return {"comparable_physical": physical, "variance": physical - args["ledger_at_cutoff"]}


def effective_moa(args):
    as_of = date.fromisoformat(args["business_date"])
    ordered = sorted(args["terms"], key=lambda row: date.fromisoformat(row["effective_from"]))
    effective, upcoming = None, None
    for row in ordered:
        if date.fromisoformat(row["effective_from"]) <= as_of:
            effective = row["moa_cny"]
        elif upcoming is None:
            upcoming = row["moa_cny"]
    return {"effective_cny": effective, "next_cny": upcoming}


CALCULATORS = {
    function.__name__: function
    for function in (
        wms_dedupe,
        approval,
        minimums,
        top_up,
        partial_receipt,
        three_way_match,
        case_multiple,
        pallet_units,
        reorder_point,
        cycle_count,
        effective_moa,
    )
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class ScenarioEvaluation(unittest.TestCase):
    def test_answers_derive_from_synthetic_inputs(self):
        corpus = read_json(RUNTIME)
        fixtures = read_json(HERE / "scenario_evaluation.json")
        industry_ids = {row["id"] for row in read_json(RUNTIME.with_name("catalog.json"))}
        self.assertEqual(fixtures["schema_version"], 1)
        self.assertEqual(len(corpus), 12)
        by_id = {card["id"]: card for card in corpus}
        self.assertEqual(len(by_id), len(corpus))
        self.assertCountEqual(by_id, [case["id"] for case in fixtures["cases"]])
        all_aliases = set()
        for case in fixtures["cases"]:
            sid = case["id"]
            with self.subTest(scenario=sid):
                card = by_id[sid]
                self.assertIn(case["scope"], {"qimu_rule_illustration", "industry_hypothetical"})
                self.assertEqual(CALCULATORS[case["calculator"]](case["input"]), case["expected"])
                self.assertTrue(card["answer"].startswith("【模拟案例】"))
                self.assertEqual(card["source"]["title"], "栖木家居模拟案例库")
                self.assertEqual(card["source"]["reference"], "SIM-" + sid.removeprefix("scenario-"))
                self.assertTrue(card["title"] and card["question"] and card["related"])
                self.assertTrue(set(card["related"]).issubset(industry_ids))
                self.assertGreaterEqual(len(card["aliases"]), 3)
                for alias in card["aliases"]:
                    self.assertTrue(alias.strip())
                    self.assertNotIn(alias, all_aliases)
                    all_aliases.add(alias)
                for fragment in case["answer_contains"]:
                    self.assertIn(fragment, card["answer"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
