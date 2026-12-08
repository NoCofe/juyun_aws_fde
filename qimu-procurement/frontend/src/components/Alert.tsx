import type { ReactNode } from "react";
import type { IconName, Tone } from "@/lib/labels";
import { Icon } from "./Icon";

interface AlertProps {
  tone: Tone | "stale";
  children: ReactNode;
  testId: string;
  /** 错误用 alert（立即读出），其他提示用 status */
  role?: "alert" | "status";
}

const ICONS: Record<Tone | "stale", IconName> = {
  success: "check",
  warning: "warning",
  danger: "cross",
  info: "info",
  muted: "info",
  stale: "warning",
};

/** 提示条：图标加文字 */
export function Alert({ tone, children, testId, role }: AlertProps) {
  const resolvedRole = role ?? (tone === "danger" ? "alert" : "status");
  const toneClass = tone === "stale" ? "qm-alert-stale" : `qm-tone-${tone}`;
  return (
    <div className={`qm-alert ${toneClass}`} role={resolvedRole} data-testid={testId}>
      <Icon name={ICONS[tone]} size={20} />
      <div className="qm-alert-body">{children}</div>
    </div>
  );
}
