// 示例接口：只在 NEXT_PUBLIC_QM_USE_MOCKS=1 时由 src/lib/api.ts 使用，代替真实后端。
// 这里不实现业务规则（金额、起订额、审批判断都以后端为准），只返回结构正确的示例数据，方便看页面。

import type { ErrorBody, Order, UpdateLinesRequest } from "@/lib/types";
import {
  CHECK_DATE,
  SYNCED_AT,
  makeAuditEvent,
  makeOrder,
  mockOverview,
  mockPlans,
  mockUsers,
} from "./data";

interface MockState {
  userId: string | null;
  orders: Map<string, Order>;
  checkDate: string;
  syncedAt: string;
}

const state: MockState = {
  userId: null,
  orders: new Map(),
  checkDate: CHECK_DATE,
  syncedAt: SYNCED_AT,
};

function json(status: number, body: unknown): Response {
  if (status === 204) return new Response(null, { status });
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function fail(status: number, code: string, message: string, details = {}): Response {
  const body: ErrorBody = { error: { code, message, details } };
  return json(status, body);
}

type Handler = (match: RegExpMatchArray, body: Record<string, unknown>) => Response;

function nextPoNo(): string {
  return `QM-20261207-${String(state.orders.size + 1).padStart(4, "0")}`;
}

function getOrderOr404(poNo: string, render: (order: Order) => Response): Response {
  const order = state.orders.get(poNo);
  return order ? render(order) : fail(404, "NOT_FOUND", "没有找到这张采购单");
}

function updateOrder(poNo: string, changes: Partial<Order>): Response {
  return getOrderOr404(poNo, (order) => {
    const updated = { ...order, ...changes };
    state.orders.set(poNo, updated);
    return json(200, updated);
  });
}

function applyLineChanges(order: Order, request: UpdateLinesRequest): Order {
  const qtyBySku = new Map((request.lines ?? []).map((line) => [line.sku, line.qty]));
  const removed = new Set(request.remove ?? []);
  const lines = order.lines
    .filter((line) => !removed.has(line.sku))
    .map((line) => ({ ...line, qty: qtyBySku.get(line.sku) ?? line.qty }));
  return { ...order, lines, version: order.version + 1 };
}

const routes: [string, RegExp, Handler][] = [
  [
    "POST",
    /^\/auth\/login$/,
    (_m, body) => {
      const user = mockUsers[String(body.user_id ?? "")];
      if (!user || !body.password) return fail(401, "UNAUTHENTICATED", "账号或密码不正确");
      state.userId = user.user_id;
      return json(200, { token: "mock-token", user });
    },
  ],
  [
    "POST",
    /^\/auth\/logout$/,
    () => {
      state.userId = null;
      return json(204, null);
    },
  ],
  [
    "GET",
    /^\/auth\/me$/,
    () =>
      state.userId ? json(200, mockUsers[state.userId]) : fail(401, "UNAUTHENTICATED", "请先登录"),
  ],
  [
    "GET",
    /^\/replenishment\/overview$/,
    () =>
      json(200, { ...mockOverview, check_date: state.checkDate, data_synced_at: state.syncedAt }),
  ],
  [
    "GET",
    /^\/replenishment\/suppliers\/([^/]+)\/plan$/,
    (m) => {
      const plan = mockPlans[m[1]] ?? { ...mockPlans.S01, supplier_id: m[1] };
      return json(200, plan);
    },
  ],
  [
    "POST",
    /^\/replenishment\/suppliers\/([^/]+)\/top-up-check$/,
    (m, body) => {
      const plan = mockPlans[decodeURIComponent(m[1])];
      const sku = String(body.sku ?? "");
      if (plan?.excluded.some((item) => item.sku === sku && item.reason_code === "DISCONTINUED"))
        return fail(422, "DISCONTINUED_PRODUCT", "该商品已停产，不能用来凑单");
      if (plan?.lines.some((line) => line.sku === sku && line.line_type === "TOP_UP"))
        return json(200, {});
      return fail(422, "NOT_TOP_UP_CANDIDATE", "该商品不适合用来凑单");
    },
  ],
  [
    "POST",
    /^\/purchase-orders\/drafts$/,
    (_m, body) => {
      const supplierId = String(body.supplier_id ?? "");
      if (mockPlans[supplierId] && !mockPlans[supplierId].meets_moa) {
        return fail(422, "MOA_NOT_REACHABLE", "凑不够起订额，不能生成草稿", {
          gap_cny: mockPlans[supplierId].gap_cny,
        });
      }
      const order = makeOrder({ po_no: nextPoNo(), supplier_id: supplierId });
      state.orders.set(order.po_no, order);
      return json(201, order);
    },
  ],
  [
    "GET",
    /^\/purchase-orders(?:\?.*)?$/,
    () => {
      const items = Array.from(state.orders.values());
      const reminders = items
        .filter(
          (order) =>
            (order.status === "SUBMITTED" || order.status === "APPROVED") &&
            order.lines_not_in_wms > 0,
        )
        .map((order) => ({ po_no: order.po_no, lines_not_in_wms: order.lines_not_in_wms }));
      return json(200, { items, reminders });
    },
  ],
  [
    "GET",
    /^\/purchase-orders\/([^/?]+)$/,
    (m) => getOrderOr404(decodeURIComponent(m[1]), (order) => json(200, order)),
  ],
  [
    "PATCH",
    /^\/purchase-orders\/([^/]+)\/lines$/,
    (m, body) =>
      getOrderOr404(decodeURIComponent(m[1]), (order) => {
        const updated = applyLineChanges(order, body as unknown as UpdateLinesRequest);
        state.orders.set(updated.po_no, updated);
        return json(200, updated);
      }),
  ],
  [
    "POST",
    /^\/purchase-orders\/([^/]+)\/confirm$/,
    (m) =>
      updateOrder(decodeURIComponent(m[1]), {
        status: "SUBMITTED",
        confirmed_at: "2026-12-07T10:12:00+08:00",
      }),
  ],
  [
    "GET",
    /^\/approvals\/pending$/,
    () =>
      json(200, {
        items: Array.from(state.orders.values()).filter((o) => o.status === "PENDING_APPROVAL"),
      }),
  ],
  [
    "POST",
    /^\/approvals\/([^/]+)\/approve$/,
    (m) => updateOrder(decodeURIComponent(m[1]), { status: "APPROVED", approver_name: "陈思远" }),
  ],
  [
    "POST",
    /^\/approvals\/([^/]+)\/reject$/,
    (m, body) => {
      if (!String(body.reason ?? "").trim()) return fail(422, "REASON_REQUIRED", "请写驳回原因");
      return updateOrder(decodeURIComponent(m[1]), {
        status: "REJECTED",
        rejection_reason: String(body.reason),
      });
    },
  ],
  [
    "GET",
    /^\/audit\?po_no=([^&]+)/,
    (m) => {
      const poNo = decodeURIComponent(m[1]);
      if (!state.orders.has(poNo))
        return fail(404, "NOT_FOUND", "没有找到这个单号的记录，或你没有权限查看");
      return json(200, { items: [makeAuditEvent({ po_no: poNo })] });
    },
  ],
  [
    "GET",
    /^\/simulation\/state$/,
    () => json(200, { check_date: state.checkDate, data_synced_at: state.syncedAt }),
  ],
  [
    "POST",
    /^\/simulation\/sync$/,
    (_m, body) => {
      state.syncedAt = String(body.synced_at ?? state.syncedAt);
      return json(200, { voided_drafts: 0 });
    },
  ],
  [
    "PUT",
    /^\/simulation\/check-date$/,
    (_m, body) => {
      state.checkDate = String(body.check_date ?? state.checkDate);
      return json(200, { check_date: state.checkDate });
    },
  ],
  ["POST", /^\/simulation\/wms-po-lines$/, () => json(201, {})],
  [
    "POST",
    /^\/simulation\/reset$/,
    () => {
      state.orders.clear();
      state.checkDate = CHECK_DATE;
      state.syncedAt = SYNCED_AT;
      return json(200, {});
    },
  ],
];

/** 与 fetch 签名相同的示例实现；url 形如 /api/v1/... */
export async function mockFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const path = url.replace(/^\/api\/v1/, "");
  const method = (init.method ?? "GET").toUpperCase();
  const body = typeof init.body === "string" && init.body ? JSON.parse(init.body) : {};
  for (const [routeMethod, pattern, handler] of routes) {
    const match = path.match(pattern);
    if (routeMethod === method && match) return handler(match, body);
  }
  return fail(404, "NOT_FOUND", "示例数据里没有这个接口");
}
