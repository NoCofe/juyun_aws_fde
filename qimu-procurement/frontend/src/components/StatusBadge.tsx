import { ORDER_STATUS_LABELS, type StatusLabel } from "@/lib/labels";
import type { OrderStatus } from "@/lib/types";
import { Icon } from "./Icon";

interface StatusBadgeProps {
  /** 直接给出标签，或给采购单状态由组件查中文 */
  label?: StatusLabel;
  status?: OrderStatus;
  /** 追加在文字后面，例如「差 3,570」 */
  suffix?: string;
  testId?: string;
}

/** 状态标签：同时显示图标和文字，不只靠颜色区分（NFR6）。 */
export function StatusBadge({ label, status, suffix, testId = "status-badge" }: StatusBadgeProps) {
  const resolved: StatusLabel | undefined =
    label ?? (status ? ORDER_STATUS_LABELS[status] : undefined);
  if (!resolved) {
    return <span data-testid={testId}>{status ?? "-"}</span>;
  }
  return (
    <span className={`qm-badge qm-tone-${resolved.tone}`} data-testid={testId}>
      <Icon name={resolved.icon} />
      <span>
        {resolved.text}
        {suffix ? ` ${suffix}` : ""}
      </span>
    </span>
  );
}
