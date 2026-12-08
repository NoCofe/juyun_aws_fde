// 按接口契约 C4 写的示例数据，只用于后端未就绪时开发页面（NEXT_PUBLIC_QM_USE_MOCKS=1）和前端测试。
// 数字取自检查日 2026-12-07 的标准答案，只用来示意；页面以后端实际返回为准。

import type { AuditEvent, Moa, Order, Overview, Plan, SupplierSummary, User } from "@/lib/types";

export const SYNCED_AT = "2026-12-07T06:00:00+08:00";
export const CHECK_DATE = "2026-12-07";

export const mockUsers: Record<string, User> = {
  B01: { user_id: "B01", name: "林悦", role: "buyer", menus: ["replenishment", "my-orders"] },
  B02: { user_id: "B02", name: "周航", role: "buyer", menus: ["replenishment", "my-orders"] },
  M01: { user_id: "M01", name: "陈思远", role: "manager", menus: ["approvals", "audit"] },
  admin: { user_id: "admin", name: "测试", role: "admin", menus: ["simulation", "audit"] },
};

function moa(moaCny: string, effectiveFrom = "2026-01-01"): Moa {
  return { moa_cny: moaCny, effective_from: effectiveFrom };
}

export function makeSupplierSummary(overrides: Partial<SupplierSummary> = {}): SupplierSummary {
  return {
    supplier_id: "S01",
    supplier_name: "北岸布艺",
    moa: moa("8000.00"),
    next_moa: moa("9000.00", "2026-12-08"),
    total_cny: "8060.00",
    meets_moa: true,
    gap_cny: "0.00",
    needs_approval: false,
    next_action: "VIEW_PLAN",
    draft: null,
    ...overrides,
  };
}

export const mockOverview: Overview = {
  check_date: CHECK_DATE,
  data_synced_at: SYNCED_AT,
  data_stale: false,
  suppliers: [
    makeSupplierSummary(),
    makeSupplierSummary({
      supplier_id: "S02",
      supplier_name: "暖居电器",
      moa: moa("5000.00"),
      next_moa: null,
      total_cny: "20712.00",
    }),
    makeSupplierSummary({
      supplier_id: "S03",
      supplier_name: "山川家具",
      moa: moa("20000.00"),
      next_moa: null,
      total_cny: "50420.00",
      needs_approval: true,
    }),
    makeSupplierSummary({
      supplier_id: "S04",
      supplier_name: "明光灯饰",
      moa: moa("10000.00"),
      next_moa: null,
      total_cny: "6430.00",
      meets_moa: false,
      gap_cny: "3570.00",
      next_action: "VIEW_OPTIONS",
    }),
    makeSupplierSummary({
      supplier_id: "S06",
      supplier_name: "云栖厨具",
      moa: moa("4000.00"),
      next_moa: null,
      total_cny: "4378.00",
    }),
  ],
  not_replenished: [
    {
      supplier_id: "S06",
      sku: "P0601",
      product_name: "不粘炒锅",
      reason_code: "ON_ORDER_SUFFICIENT",
      po_nos: [],
      reason: "现有 + 在途已足够",
    },
  ],
  moas_applied: [
    {
      supplier_id: "S01",
      supplier_name: "北岸布艺",
      moa: moa("8000.00"),
      next_moa: moa("9000.00", "2026-12-08"),
    },
    { supplier_id: "S02", supplier_name: "暖居电器", moa: moa("5000.00"), next_moa: null },
    { supplier_id: "S03", supplier_name: "山川家具", moa: moa("20000.00"), next_moa: null },
    { supplier_id: "S04", supplier_name: "明光灯饰", moa: moa("10000.00"), next_moa: null },
    { supplier_id: "S06", supplier_name: "云栖厨具", moa: moa("4000.00"), next_moa: null },
  ],
};

const basePlan = {
  check_date: CHECK_DATE,
  data_synced_at: SYNCED_AT,
  data_stale: false,
  excluded: [],
  last_rejection: null,
  options: [],
};

export const mockPlans: Record<string, Plan> = {
  S01: {
    ...basePlan,
    supplier_id: "S01",
    supplier_name: "北岸布艺",
    moa: moa("8000.00"),
    next_moa: moa("9000.00", "2026-12-08"),
    lines: [
      {
        sku: "P0101",
        product_name: "遮光窗帘 1.5m",
        line_type: "REPLENISH",
        qty: 45,
        unit_cost_cny: "120.00",
        amount_cny: "5400.00",
        cover_ratio: "0.7500",
        reason: "现有 + 在途 15 不超过最低库存 20",
      },
      {
        sku: "P0103",
        product_name: "遮光窗帘 2.0m",
        line_type: "TOP_UP",
        qty: 16,
        unit_cost_cny: "150.00",
        amount_cny: "2400.00",
        cover_ratio: "1.4000",
        reason: "覆盖率最低 1.4；受最高库存限制只能加 16 件",
      },
      {
        sku: "P0102",
        product_name: "纱帘 1.5m",
        line_type: "TOP_UP",
        qty: 4,
        unit_cost_cny: "65.00",
        amount_cny: "260.00",
        cover_ratio: "1.4667",
        reason: "覆盖率次低 1.4667；补足差额需 4 件",
      },
    ],
    total_cny: "8060.00",
    meets_moa: true,
    gap_cny: "0.00",
    needs_approval: false,
  },
  S04: {
    ...basePlan,
    supplier_id: "S04",
    supplier_name: "明光灯饰",
    moa: moa("10000.00"),
    next_moa: null,
    lines: [
      {
        sku: "P0401",
        product_name: "LED 吸顶灯",
        line_type: "REPLENISH",
        qty: 17,
        unit_cost_cny: "260.00",
        amount_cny: "4420.00",
        cover_ratio: "0.8000",
        reason: "现有 + 在途不超过最低库存",
      },
      {
        sku: "P0403",
        product_name: "北欧落地灯",
        line_type: "TOP_UP",
        qty: 3,
        unit_cost_cny: "320.00",
        amount_cny: "960.00",
        cover_ratio: "1.8000",
        reason: "加满到最高库存",
      },
      {
        sku: "P0402",
        product_name: "护眼台灯",
        line_type: "TOP_UP",
        qty: 4,
        unit_cost_cny: "150.00",
        amount_cny: "600.00",
        cover_ratio: "2.0000",
        reason: "加满到最高库存",
      },
      {
        sku: "P0404",
        product_name: "LED 灯泡 6 只装",
        line_type: "TOP_UP",
        qty: 10,
        unit_cost_cny: "45.00",
        amount_cny: "450.00",
        cover_ratio: "2.3333",
        reason: "加满到最高库存",
      },
    ],
    total_cny: "6430.00",
    meets_moa: false,
    gap_cny: "3570.00",
    needs_approval: false,
    options: ["WAIT_NEXT_DAY", "NEGOTIATE_WAIVER", "REPORT_RISK"],
    excluded: [{ sku: "P0405", product_name: "水晶吊灯", reason_code: "DISCONTINUED" }],
  },
};

export function makeOrder(overrides: Partial<Order> = {}): Order {
  const plan = mockPlans.S01;
  return {
    po_no: "QM-20261207-0001",
    supplier_id: plan.supplier_id,
    supplier_name: plan.supplier_name,
    buyer_id: "B01",
    buyer_name: "林悦",
    approver_name: null,
    check_date: CHECK_DATE,
    status: "DRAFT",
    version: 1,
    suggested_total_cny: "8060.00",
    current_total_cny: "8060.00",
    decision_amount_cny: "8060.00",
    moa: plan.moa ?? moa("8000.00"),
    max_reducible_cny: "60.00",
    data_synced_at: SYNCED_AT,
    lines: plan.lines.map((line) => ({
      ...line,
      suggested_qty: line.qty,
      in_wms: false,
      removable: line.line_type === "TOP_UP",
    })),
    lines_not_in_wms: plan.lines.length,
    void_reason: null,
    rejection_reason: null,
    created_at: "2026-12-07T09:40:00+08:00",
    confirmed_at: null,
    decided_at: null,
    ...overrides,
  };
}

export function makeAuditEvent(overrides: Partial<AuditEvent> = {}): AuditEvent {
  return {
    event_id: "E1",
    po_no: "QM-20261207-0001",
    action: "GENERATED",
    actor_id: "B01",
    actor_name: "林悦",
    occurred_at: "2026-12-07T09:40:00+08:00",
    suggested_total_cny: "8060.00",
    current_total_cny: "8060.00",
    decision_amount_cny: "8060.00",
    data_synced_at: SYNCED_AT,
    moa: moa("8000.00"),
    reason: null,
    ...overrides,
  };
}
