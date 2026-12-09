// 接口契约 C4 的数据结构（inception/contract-design/contract-summary.md 第 2 节、第 6 节）。
// 金额、覆盖率在 JSON 中是字符串（精确小数），数量是整数，时间是带时区的 ISO 8601。

export type Role = "buyer" | "manager" | "admin";

export type MenuKey =
  "replenishment" | "my-orders" | "approvals" | "audit" | "simulation" | "assistant" | "agent-runs";

export type OrderStatus =
  "DRAFT" | "VOID" | "SUBMITTED" | "PENDING_APPROVAL" | "APPROVED" | "REJECTED" | "IN_WMS";

export type VoidReason = "REPLACED" | "DATA_UPDATED";

export type LineType = "REPLENISH" | "TOP_UP";

export type NotReplenishedReason = "ON_ORDER_SUFFICIENT" | "SYSTEM_PO_IN_TRANSIT" | "DISCONTINUED";

export type MoaOption = "WAIT_NEXT_DAY" | "NEGOTIATE_WAIVER" | "REPORT_RISK";

export type NextAction = "VIEW_PLAN" | "VIEW_OPTIONS" | "VIEW_DRAFT";

export type AuditAction =
  | "GENERATED"
  | "MODIFIED"
  | "VOIDED"
  | "CONFIRMED_SUBMITTED"
  | "CONFIRMED_PENDING"
  | "APPROVED"
  | "REJECTED"
  | "IN_WMS";

export type DraftInvalidReason =
  "VOID" | "NOT_LATEST" | "STALE_VERSION" | "DATA_RESYNCED" | "EXCEEDS_MAX" | "BELOW_MOA";

/** 金额字符串，保留 2 位小数，例如 "8060.00" */
export type MoneyString = string;

export interface User {
  user_id: string;
  name: string;
  role: Role;
  menus?: string[];
}

export interface LoginResponse {
  token: string;
  user: User;
}

export interface Moa {
  moa_cny: MoneyString;
  effective_from: string;
}

export interface PlanLine {
  sku: string;
  product_name: string;
  line_type: LineType;
  qty: number;
  unit_cost_cny: MoneyString;
  amount_cny: MoneyString;
  cover_ratio: string;
  reason: string;
  room_qty?: number;
}

export interface DraftRef {
  po_no: string;
  version: number;
}

export interface SupplierSummary {
  supplier_id: string;
  supplier_name: string;
  moa: Moa;
  next_moa: Moa | null;
  total_cny: MoneyString;
  meets_moa: boolean;
  gap_cny: MoneyString;
  needs_approval: boolean;
  next_action: NextAction;
  draft: DraftRef | null;
}

export interface NotReplenished {
  supplier_id: string;
  sku: string;
  product_name: string;
  reason_code: NotReplenishedReason | string;
  po_nos: string[];
  reason: string;
}

export interface MoaApplied {
  supplier_id: string;
  supplier_name: string;
  moa: Moa | null;
  next_moa: Moa | null;
}

export interface Overview {
  check_date: string;
  data_synced_at: string;
  data_stale: boolean;
  suppliers: SupplierSummary[];
  not_replenished: NotReplenished[];
  moas_applied?: MoaApplied[];
}

export interface ExcludedProduct {
  sku: string;
  product_name: string;
  reason_code: string;
}

export interface Plan {
  supplier_id: string;
  supplier_name: string;
  check_date: string;
  data_synced_at: string;
  data_stale: boolean;
  moa: Moa | null;
  next_moa: Moa | null;
  lines: PlanLine[];
  total_cny: MoneyString;
  meets_moa: boolean;
  gap_cny: MoneyString;
  needs_approval: boolean;
  options: MoaOption[];
  excluded: ExcludedProduct[];
  last_rejection: { po_no: string; reason: string } | null;
  not_replenished?: NotReplenished[];
}

export interface OrderLine extends PlanLine {
  suggested_qty: number;
  in_wms: boolean;
  removable: boolean;
}

export interface Order {
  po_no: string;
  supplier_id: string;
  supplier_name: string;
  buyer_id: string;
  buyer_name?: string;
  approver_name?: string | null;
  check_date: string;
  status: OrderStatus;
  version: number;
  suggested_total_cny: MoneyString;
  current_total_cny: MoneyString;
  decision_amount_cny: MoneyString;
  moa: Moa;
  max_reducible_cny?: MoneyString | null;
  data_synced_at: string;
  lines: OrderLine[];
  lines_not_in_wms: number;
  void_reason: VoidReason | null;
  rejection_reason: string | null;
  created_at: string;
  confirmed_at: string | null;
  decided_at: string | null;
}

export interface OrderReminder {
  po_no: string;
  lines_not_in_wms: number;
}

export interface OrderList {
  items: Order[];
  reminders: OrderReminder[];
}

export interface PendingApprovals {
  items: Order[];
}

export interface AuditEvent {
  event_id: string;
  po_no: string;
  action: AuditAction;
  actor_id: string;
  actor_name?: string;
  occurred_at: string;
  suggested_total_cny: MoneyString;
  current_total_cny: MoneyString;
  decision_amount_cny: MoneyString;
  data_synced_at: string;
  moa: Moa;
  reason: string | null;
}

export interface AuditList {
  items: AuditEvent[];
}

export interface SimulationState {
  check_date: string;
  data_synced_at: string;
}

export interface SimulationSyncResult {
  voided_drafts?: number;
}

export interface UpdateLinesRequest {
  version: number;
  lines?: { sku: string; qty: number }[];
  remove?: string[];
}

export interface WmsPoLineImport {
  source_ref: string;
  sku: string;
  qty: number;
  wms_po_id?: string;
}

/** 统一错误格式 {"error": {"code", "message", "details"}} */
export interface ErrorBody {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
  };
}

export interface AssistantLink {
  label: string;
  href: string;
}

export interface AssistantSource {
  title: string;
  reference: string;
  url?: string | null;
}

/** 本轮回答用到的模型调用和工具调用（简表，供聊天窗口显示依据）。 */
export interface AssistantStep {
  type: "model" | "tool";
  name: string;
  duration_ms: number;
}

export interface AssistantChatResponse {
  reply: string;
  sources?: AssistantSource[];
  links?: AssistantLink[];
  /** 本次对话的续询凭据。前端只原样转回服务端，不读取或保存。 */
  context?: string | null;
  /** 二期：会话编号，同一页面的后续提问原样带回，保持多轮上下文。 */
  session_id?: string | null;
  turn_id?: number | string | null;
  steps?: AssistantStep[];
}

export type AgentMode = "rules" | "agent-local" | "agentcore";

/** 助手运行记录：一个会话（后端 agent_session）。 */
export interface AgentRunSession {
  session_id: string;
  user_id: string;
  user_role: Role | string;
  mode: AgentMode | string;
  prompt_version: string | null;
  model_id: string | null;
  started_at: string;
  last_active_at: string;
  turn_count: number;
  total_input_tokens: number | null;
  total_output_tokens: number | null;
  last_status: "ok" | "error" | "refused" | null;
}

export interface AgentRunList {
  items: AgentRunSession[];
  page: number;
  page_size: number;
  total: number;
}

/** 一次模型调用或工具调用；输入输出只保存摘要。 */
export interface AgentRunStep {
  step_id: number | string;
  seq: number;
  type: "model" | "tool" | "guard";
  name: string;
  input_summary: string | null;
  output_summary: string | null;
  started_at: string | null;
  duration_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  error: string | null;
}

export interface AgentRunTurn {
  turn_id: number | string;
  turn_no: number;
  user_message: string;
  reply: string | null;
  may_draft: boolean;
  po_no: string | null;
  trace_id: string | null;
  status: string;
  error: string | null;
  duration_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  created_at: string;
  steps: AgentRunStep[];
}

export interface AgentRunDetail extends AgentRunSession {
  turns: AgentRunTurn[];
}
