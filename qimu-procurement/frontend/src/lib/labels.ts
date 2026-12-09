// 枚举的中文显示（契约第 2 节：前端负责把枚举翻译成中文显示）。

import type {
  AuditAction,
  DraftInvalidReason,
  LineType,
  MenuKey,
  MoaOption,
  NotReplenishedReason,
  OrderStatus,
  Role,
  VoidReason,
} from "./types";

export type Tone = "success" | "warning" | "danger" | "info" | "muted";

export type IconName = "check" | "warning" | "cross" | "clock" | "pencil" | "ban" | "box" | "info";

export interface StatusLabel {
  text: string;
  tone: Tone;
  icon: IconName;
}

export const ORDER_STATUS_LABELS: Record<OrderStatus, StatusLabel> = {
  DRAFT: { text: "草稿", tone: "info", icon: "pencil" },
  VOID: { text: "已作废", tone: "muted", icon: "ban" },
  SUBMITTED: { text: "已提交", tone: "info", icon: "check" },
  PENDING_APPROVAL: { text: "待审批", tone: "warning", icon: "clock" },
  APPROVED: { text: "已批准", tone: "success", icon: "check" },
  REJECTED: { text: "已驳回", tone: "danger", icon: "cross" },
  IN_WMS: { text: "已入 WMS", tone: "success", icon: "box" },
};

export const MOA_MET_LABEL: StatusLabel = { text: "已达起订额", tone: "success", icon: "check" };
export const MOA_NOT_MET_LABEL: StatusLabel = {
  text: "未达起订额",
  tone: "warning",
  icon: "warning",
};

export const LINE_TYPE_LABELS: Record<LineType, string> = {
  REPLENISH: "补货",
  TOP_UP: "凑单",
};

export const VOID_REASON_LABELS: Record<VoidReason, string> = {
  REPLACED: "被新草稿替换",
  DATA_UPDATED: "数据已更新",
};

export const NOT_REPLENISHED_LABELS: Record<NotReplenishedReason, string> = {
  ON_ORDER_SUFFICIENT: "现有 + 在途已足够",
  SYSTEM_PO_IN_TRANSIT: "已有本系统采购单在途",
  DISCONTINUED: "已停产",
};

export const MOA_OPTION_LABELS: Record<MoaOption, string> = {
  WAIT_NEXT_DAY: "这次不下，等下一个补货日重新计算",
  NEGOTIATE_WAIVER: "打电话和供应商协商这次免起订额，谈成后直接在 WMS 下单",
  REPORT_RISK: "告诉采购部经理这家供应商有缺货风险",
};

export const ROLE_LABELS: Record<Role, string> = {
  buyer: "采购员",
  manager: "采购部经理",
  admin: "管理员",
};

export const DRAFT_INVALID_LABELS: Record<DraftInvalidReason, string> = {
  VOID: "草稿已作废",
  NOT_LATEST: "已有这家供应商更新的草稿",
  STALE_VERSION: "草稿已被修改过，当前页面不是最新版本",
  DATA_RESYNCED: "数据已重新同步",
  EXCEEDS_MAX: "有商品超过最高库存",
  BELOW_MOA: "合计低于起订额",
};

export const AUDIT_ACTION_LABELS: Record<AuditAction, string> = {
  GENERATED: "生成",
  MODIFIED: "修改",
  VOIDED: "作废",
  CONFIRMED_SUBMITTED: "确认提交",
  CONFIRMED_PENDING: "确认转审批",
  APPROVED: "批准",
  REJECTED: "驳回",
  IN_WMS: "已入 WMS",
};

export interface MenuItem {
  key: MenuKey;
  label: string;
  href: string;
}

export const MENU_ITEMS: Record<MenuKey, MenuItem> = {
  replenishment: { key: "replenishment", label: "今日补货", href: "/replenishment" },
  "my-orders": { key: "my-orders", label: "我的采购单", href: "/orders" },
  approvals: { key: "approvals", label: "待审批", href: "/approvals" },
  audit: { key: "audit", label: "审计记录", href: "/audit" },
  simulation: { key: "simulation", label: "模拟入口", href: "/simulation" },
  assistant: { key: "assistant", label: "采购助手", href: "/assistant" },
  "agent-runs": { key: "agent-runs", label: "运行记录", href: "/agent-runs" },
};

const DEFAULT_MENUS: Record<Role, MenuKey[]> = {
  buyer: ["replenishment", "my-orders", "assistant"],
  manager: ["approvals", "audit", "assistant"],
  admin: ["simulation", "audit"],
};

function isMenuKey(value: string): value is MenuKey {
  return Object.hasOwn(MENU_ITEMS, value);
}

/**
 * 顶栏菜单：优先用后端返回的 menus，没有时按角色给默认菜单。
 * 采购助手对采购员和经理显示；助手运行记录对经理和管理员显示（二期 FR7.3）。
 */
export function menusFor(role: Role, menus?: string[]): MenuItem[] {
  const keys = menus && menus.length > 0 ? menus.filter(isMenuKey) : DEFAULT_MENUS[role];
  const existing = keys.filter((key) => key !== "assistant" && key !== "agent-runs");
  const assistant: MenuKey[] = role === "admin" ? [] : ["assistant"];
  const runs: MenuKey[] = role === "buyer" ? [] : ["agent-runs"];
  return [...existing, ...assistant, ...runs].map((key) => MENU_ITEMS[key]);
}

/** 登录后的首页 */
export function homePathFor(role: Role): string {
  return MENU_ITEMS[DEFAULT_MENUS[role][0]].href;
}

/** 查不到的枚举值原样显示，不让页面出错 */
export function labelOf<K extends string>(table: Record<K, string>, value: string): string {
  return (table as Record<string, string>)[value] ?? value;
}
