// 助手工具、运行模式和运行状态的中文显示；查不到的值原样显示。
import { labelOf } from "@/lib/labels";

export const TOOL_LABELS: Record<string, string> = {
  replenishment_overview: "今日补货总览",
  replenishment_plan: "供应商补货方案",
  top_up_check: "凑单资格检查",
  my_orders: "我的采购单",
  pending_approvals: "待审批采购单",
  procurement_policy: "内部制度",
  procurement_knowledge: "行业知识与模拟案例",
  create_draft: "生成采购单草稿",
};

export const MODE_LABELS: Record<string, string> = {
  rules: "规则版",
  "agent-local": "本机 Agent",
  agentcore: "AgentCore",
};

export const RUN_STATUS_LABELS: Record<string, string> = {
  ok: "正常",
  error: "出错",
  refused: "已拒绝",
};

export const STEP_TYPE_LABELS: Record<string, string> = {
  model: "模型调用",
  tool: "工具调用",
  guard: "规则检查",
};

export function toolLabel(name: string): string {
  return labelOf(TOOL_LABELS, name);
}

/** 120 → "120 毫秒"；4400 → "4.4 秒" */
export function formatDuration(ms: number | null | undefined): string {
  if (typeof ms !== "number" || !Number.isFinite(ms) || ms < 0) return "-";
  return ms < 1000 ? `${Math.round(ms)} 毫秒` : `${(ms / 1000).toFixed(1)} 秒`;
}

/** 输入 / 输出 token；都没有时显示 "-" */
export function formatTokens(input: number | null | undefined, output: number | null | undefined) {
  if (typeof input !== "number" && typeof output !== "number") return "-";
  return `${input ?? "-"} / ${output ?? "-"}`;
}
