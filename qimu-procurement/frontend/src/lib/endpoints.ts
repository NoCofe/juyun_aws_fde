// 契约 C4 各接口的调用函数，路径和请求体与 contract-summary.md 第 6 节一致。

import { apiRequest } from "./api";
import type {
  AgentRunDetail,
  AgentRunList,
  AssistantChatResponse,
  AuditList,
  LoginResponse,
  Order,
  OrderList,
  Overview,
  PendingApprovals,
  Plan,
  SimulationState,
  SimulationSyncResult,
  UpdateLinesRequest,
  User,
  WmsPoLineImport,
} from "./types";

const seg = encodeURIComponent;

export const login = (userId: string, password: string) =>
  apiRequest<LoginResponse>("/auth/login", {
    method: "POST",
    body: { user_id: userId, password },
    redirectOn401: false,
  });

export const logout = () =>
  apiRequest<void>("/auth/logout", { method: "POST", redirectOn401: false });

export const getMe = () => apiRequest<User>("/auth/me", { redirectOn401: false });

export const getOverview = () => apiRequest<Overview>("/replenishment/overview");

export const getPlan = (supplierId: string) =>
  apiRequest<Plan>(`/replenishment/suppliers/${seg(supplierId)}/plan`);

export const checkTopUp = (supplierId: string, sku: string) =>
  apiRequest<void>(`/replenishment/suppliers/${seg(supplierId)}/top-up-check`, {
    method: "POST",
    body: { sku },
  });

export const createDraft = (supplierId: string) =>
  apiRequest<Order>("/purchase-orders/drafts", {
    method: "POST",
    body: { supplier_id: supplierId },
  });

export const listMyOrders = () => apiRequest<OrderList>("/purchase-orders");

export const getOrder = (poNo: string) => apiRequest<Order>(`/purchase-orders/${seg(poNo)}`);

export const updateOrderLines = (poNo: string, request: UpdateLinesRequest) =>
  apiRequest<Order>(`/purchase-orders/${seg(poNo)}/lines`, { method: "PATCH", body: request });

export const confirmOrder = (poNo: string, version: number) =>
  apiRequest<Order>(`/purchase-orders/${seg(poNo)}/confirm`, {
    method: "POST",
    body: { version },
  });

export const listPendingApprovals = () => apiRequest<PendingApprovals>("/approvals/pending");

export const approveOrder = (poNo: string) =>
  apiRequest<Order>(`/approvals/${seg(poNo)}/approve`, { method: "POST" });

export const rejectOrder = (poNo: string, reason: string) =>
  apiRequest<Order>(`/approvals/${seg(poNo)}/reject`, { method: "POST", body: { reason } });

export const getAudit = (poNo: string) => apiRequest<AuditList>(`/audit?po_no=${seg(poNo)}`);

export const getSimulationState = () => apiRequest<SimulationState>("/simulation/state");

export const simulateSync = (syncedAt: string) =>
  apiRequest<SimulationSyncResult>("/simulation/sync", {
    method: "POST",
    body: { synced_at: syncedAt },
  });

export const setCheckDate = (checkDate: string) =>
  apiRequest<unknown>("/simulation/check-date", {
    method: "PUT",
    body: { check_date: checkDate },
  });

export const importWmsPoLine = (line: WmsPoLineImport) =>
  apiRequest<unknown>("/simulation/wms-po-lines", { method: "POST", body: line });

export const resetSimulation = () => apiRequest<unknown>("/simulation/reset", { method: "POST" });

/** 询问采购助手。不调用确认、审批等业务接口；同一会话带上次返回的 session_id。 */
export const askAssistant = (
  message: string,
  context: string | null,
  sessionId: string | null = null,
) =>
  apiRequest<AssistantChatResponse>("/assistant/chat", {
    method: "POST",
    body: {
      message,
      ...(context ? { context } : {}),
      ...(sessionId ? { session_id: sessionId } : {}),
    },
  });

/** 助手运行记录：会话列表（每页 50 条，后端按角色过滤）。 */
export const listAgentRuns = (page: number) =>
  apiRequest<AgentRunList>(`/agent-runs?page=${seg(String(page))}`);
export const getAgentRun = (sessionId: string) =>
  apiRequest<AgentRunDetail>(`/agent-runs/${seg(sessionId)}`);
/** 生成这张采购单草稿的对话。 */
export const getAgentRunByPo = (poNo: string) =>
  apiRequest<AgentRunDetail>(`/agent-runs/by-po/${seg(poNo)}`);
