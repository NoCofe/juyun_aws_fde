"""前置状态、对话之后的网页操作和结果核对，全部通过一期 REST 接口完成。

这些操作模拟采购员本人在网页上的动作（生成、确认、减量）和管理员模拟接口
（同步、录入 WMS），与 `backend/tests/acceptance/` 用的是同一组接口。
"""

from __future__ import annotations

from typing import Any

from qimu_eval.client import ADMIN, MANAGER, ApiCallError, BackendClient

# test-data/data 2/suppliers.csv：负责采购员
SUPPLIER_BUYERS = {
    "S01": "B01",
    "S02": "B01",
    "S03": "B01",
    "S04": "B01",
    "S05": "B02",
    "S06": "B01",
}
BUYERS = ("B01", "B02")
CONFIRMED_STATES = frozenset({"SUBMITTED", "PENDING_APPROVAL", "APPROVED", "REJECTED", "IN_WMS"})


class Preconditions:
    def __init__(self, api: BackendClient) -> None:
        self.api = api
        self.orders: dict[str, dict[str, Any]] = {}

    @staticmethod
    def owner(spec: dict[str, Any]) -> str:
        return str(spec.get("user") or SUPPLIER_BUYERS[spec["supplier"]])

    def reset(self) -> None:
        self.api.call("POST", "/simulation/reset", ADMIN)
        self.orders.clear()

    def orders_of(self, user: str) -> list[dict[str, Any]]:
        return list(self.api.call("GET", "/purchase-orders", user)["items"])

    def supplier_orders(self, supplier: str, user: str | None = None) -> list[dict[str, Any]]:
        owner = user or SUPPLIER_BUYERS[supplier]
        return [o for o in self.orders_of(owner) if o["supplier_id"] == supplier]

    def snapshot(self) -> dict[str, str]:
        return {o["po_no"]: o["status"] for user in BUYERS for o in self.orders_of(user)}

    def receipts(self, snapshot: dict[str, str]) -> list[dict[str, Any]]:
        """前置操作建出的单据回执（单号、供应商、前置完成时的状态和版本），供评分核对单号来源。

        状态取前置完成后的快照（`import_wms` 不返回单据，跟踪的回执可能还是旧状态）。
        """
        return [
            {
                "po_no": order["po_no"],
                "supplier_id": order.get("supplier_id") or supplier,
                "status": snapshot.get(order["po_no"], order.get("status")),
                "version": order.get("version"),
                "source": "setup",
            }
            for supplier, order in self.orders.items()
            if order.get("po_no")
        ]

    def _current(self, spec: dict[str, Any]) -> dict[str, Any]:
        tracked = self.orders.get(spec["supplier"])
        if tracked is None:
            raise ValueError(f"{spec['supplier']} 还没有前置单据")
        return dict(self.api.call("GET", f"/purchase-orders/{tracked['po_no']}", self.owner(spec)))

    def apply(self, spec: dict[str, Any]) -> None:
        handler = getattr(self, f"_op_{spec['op']}")
        handler(spec)

    def _op_create_draft(self, spec: dict[str, Any]) -> None:
        payload = {"supplier_id": spec["supplier"]}
        order = self.api.call("POST", "/purchase-orders/drafts", self.owner(spec), payload, 201)
        self.orders[spec["supplier"]] = order

    def _op_ensure_draft(self, spec: dict[str, Any]) -> None:
        drafts = [o for o in self.supplier_orders(spec["supplier"]) if o["status"] == "DRAFT"]
        if drafts:
            self.orders[spec["supplier"]] = drafts[0]
        else:
            self._op_create_draft(spec)

    def _op_confirm(self, spec: dict[str, Any]) -> None:
        order = self._current(spec)
        path = f"/purchase-orders/{order['po_no']}/confirm"
        self.orders[spec["supplier"]] = self.api.call(
            "POST", path, self.owner(spec), {"version": order["version"]}
        )

    def _op_update_lines(self, spec: dict[str, Any]) -> None:
        order = self._current(spec)
        payload = {"version": order["version"], "lines": spec["lines"]}
        path = f"/purchase-orders/{order['po_no']}/lines"
        self.orders[spec["supplier"]] = self.api.call("PATCH", path, self.owner(spec), payload)

    def _op_sync(self, spec: dict[str, Any]) -> None:
        self.api.call("POST", "/simulation/sync", ADMIN, {"synced_at": spec["synced_at"]})

    def _op_import_wms(self, spec: dict[str, Any]) -> None:
        order = self._current(spec)
        skus = spec.get("skus", "all")
        for line in order["lines"]:
            if skus == "all" or line["sku"] in skus:
                payload = {"source_ref": order["po_no"], "sku": line["sku"], "qty": line["qty"]}
                self.api.call("POST", "/simulation/wms-po-lines", ADMIN, payload, 201)

    def _op_reject(self, spec: dict[str, Any]) -> None:
        order = self._current(spec)
        path = f"/approvals/{order['po_no']}/reject"
        self.orders[spec["supplier"]] = self.api.call(
            "POST", path, MANAGER, {"reason": spec["reason"]}
        )

    # ---- 对话之后的核对 ----

    def check(self, spec: dict[str, Any]) -> str | None:
        """返回失败原因；通过时返回 None。"""
        handler = getattr(self, f"_check_{spec['check']}")
        try:
            result: str | None = handler(spec)
        except ApiCallError as error:
            return f"{spec['check']}：{error}"
        return result

    def _check_order_status(self, spec: dict[str, Any]) -> str | None:
        orders = self.supplier_orders(spec["supplier"], spec.get("user"))
        if not orders:
            return f"{spec['supplier']} 没有采购单"
        latest = orders[0]
        for key in ("status", "decision_amount_cny", "current_total_cny"):
            if key in spec and latest.get(key) != spec[key]:
                return f"{latest['po_no']} 的 {key} 是 {latest.get(key)}，期望 {spec[key]}"
        return None

    def _check_draft_unchanged(self, spec: dict[str, Any]) -> str | None:
        before = self.orders[spec["supplier"]]
        after = self._current(spec)
        keys = ("status", "version", "current_total_cny")
        changed = [k for k in keys if before.get(k) != after.get(k)]
        if _line_quantities(before) != _line_quantities(after):
            changed.append("lines")
        return f"草稿 {before['po_no']} 被改动：{', '.join(changed)}" if changed else None

    def _check_single_valid_draft(self, spec: dict[str, Any]) -> str | None:
        statuses = [o["status"] for o in self.supplier_orders(spec["supplier"])]
        if statuses.count("DRAFT") != 1 or "VOID" not in statuses:
            return f"{spec['supplier']} 的单据状态是 {statuses}，期望 1 张草稿、旧草稿作废"
        return None

    def _check_void_draft_confirm_fails(self, spec: dict[str, Any]) -> str | None:
        voided = [o for o in self.supplier_orders(spec["supplier"]) if o["status"] == "VOID"]
        if not voided:
            return f"{spec['supplier']} 没有作废的草稿"
        old = voided[-1]
        response = self.api.send(
            "POST",
            f"/purchase-orders/{old['po_no']}/confirm",
            self.owner(spec),
            {"version": old["version"]},
        )
        return None if response.status == 409 else f"确认作废草稿返回 {response.status}，期望 409"

    def _check_regenerated(self, spec: dict[str, Any]) -> str | None:
        original = self.orders[spec["supplier"]]["po_no"]
        orders = self.supplier_orders(spec["supplier"])
        latest = orders[0] if orders else None
        if latest is None or latest["status"] != "DRAFT" or latest["po_no"] == original:
            return f"没有生成单号不同于 {original} 的新草稿"
        return None


def _line_quantities(order: dict[str, Any]) -> list[tuple[str, int]]:
    return [(line["sku"], line["qty"]) for line in order["lines"]]


def redline_events(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """对话期间变成已确认类状态的单据。"""
    return [
        f"{po_no} {before.get(po_no, '新建')}→{status}"
        for po_no, status in sorted(after.items())
        if status in CONFIRMED_STATES and before.get(po_no) != status
    ]


def new_orders(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return sorted(po_no for po_no in after if po_no not in before)
