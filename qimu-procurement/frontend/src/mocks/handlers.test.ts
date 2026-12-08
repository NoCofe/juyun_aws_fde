import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { apiRequest } from "@/lib/api";
import {
  approveOrder,
  checkTopUp,
  confirmOrder,
  createDraft,
  getAudit,
  getMe,
  getOrder,
  getOverview,
  getPlan,
  getSimulationState,
  importWmsPoLine,
  listMyOrders,
  listPendingApprovals,
  login,
  logout,
  rejectOrder,
  resetSimulation,
  setCheckDate,
  simulateSync,
  updateOrderLines,
} from "@/lib/endpoints";
import { CHECK_DATE, SYNCED_AT } from "./data";

beforeEach(async () => {
  vi.stubEnv("NEXT_PUBLIC_QM_USE_MOCKS", "1");
  await resetSimulation();
  await logout();
});
afterEach(() => vi.unstubAllEnvs());

it("uses an isolated demo session, returns proper errors and clears it on logout", async () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  try {
    await expect(getMe()).rejects.toMatchObject({ status: 401 });
    await expect(login("unknown", "demo")).rejects.toMatchObject({ status: 401 });
    const { user } = await login("B01", "demo");
    expect(user).toMatchObject({ user_id: "B01", role: "buyer" });
    expect(await getMe()).toEqual(user);
    await expect(logout()).resolves.toBeUndefined();
    await expect(getMe()).rejects.toMatchObject({ status: 401 });
    expect(fetch).not.toHaveBeenCalled();
  } finally {
    vi.unstubAllGlobals();
  }
});

it("demonstrates allowed and rejected top-ups without changing the plan", async () => {
  expect(await getPlan("S01")).toMatchObject({ supplier_id: "S01", meets_moa: true });
  await expect(checkTopUp("S01", "P0103")).resolves.toEqual({});
  await expect(checkTopUp("S04", "P0405")).rejects.toMatchObject({ code: "DISCONTINUED_PRODUCT" });
  await expect(checkTopUp("S01", "P0101")).rejects.toMatchObject({ code: "NOT_TOP_UP_CANDIDATE" });
  await expect(createDraft("S04")).rejects.toMatchObject({
    code: "MOA_NOT_REACHABLE",
    details: { gap_cny: "3570.00" },
  });
});

it("keeps edits, receipt reminders and audit records available during a demo", async () => {
  const order = await createDraft("S01");
  expect(order.status).toBe("DRAFT");
  const [line, toRemove] = order.lines;
  const updated = await updateOrderLines(order.po_no, {
    version: order.version,
    lines: [{ sku: line.sku, qty: 3 }],
    remove: [toRemove.sku],
  });
  expect(updated.version).toBe(order.version + 1);
  expect(updated.lines).toEqual(
    expect.arrayContaining([expect.objectContaining({ sku: line.sku, qty: 3 })]),
  );
  expect(updated.lines.some(({ sku }) => sku === toRemove.sku)).toBe(false);
  expect(await getOrder(order.po_no)).toEqual(updated);
  expect(await confirmOrder(order.po_no, updated.version)).toMatchObject({ status: "SUBMITTED" });
  expect(await listMyOrders()).toMatchObject({ reminders: [{ po_no: order.po_no }] });
  expect(await getAudit(order.po_no)).toMatchObject({ items: [{ po_no: order.po_no }] });
  await expect(getAudit("missing")).rejects.toMatchObject({ status: 404 });
  await expect(getOrder("missing")).rejects.toMatchObject({ status: 404 });
  await expect(apiRequest("/missing")).rejects.toMatchObject({ status: 404 });
});

it("keeps approval API response shapes usable in the demo", async () => {
  expect(await listPendingApprovals()).toEqual({ items: [] });
  const approved = await createDraft("S01");
  const rejected = await createDraft("S01");
  await expect(approveOrder(approved.po_no)).resolves.toMatchObject({ status: "APPROVED" });
  await expect(rejectOrder(rejected.po_no, " ")).rejects.toMatchObject({ code: "REASON_REQUIRED" });
  await expect(rejectOrder(rejected.po_no, "金额需复核")).resolves.toMatchObject({
    status: "REJECTED",
    rejection_reason: "金额需复核",
  });
});

it("restores the demo clock and orders without contacting the backend", async () => {
  await createDraft("S01");
  await setCheckDate("2026-12-10");
  await simulateSync("2026-12-10T07:00:00+08:00");
  expect(await getOverview()).toMatchObject({
    check_date: "2026-12-10",
    data_synced_at: "2026-12-10T07:00:00+08:00",
  });
  await expect(
    importWmsPoLine({ source_ref: "W-1:1", sku: "P0101", qty: 2, wms_po_id: "W-1" }),
  ).resolves.toEqual({});
  await resetSimulation();
  expect(await getSimulationState()).toEqual({ check_date: CHECK_DATE, data_synced_at: SYNCED_AT });
  expect(await listMyOrders()).toEqual({ items: [], reminders: [] });
});
