import { formatMoney } from "@/lib/format";

interface MoneyProps {
  value: string | null | undefined;
  /** 显示「元」单位 */
  withUnit?: boolean;
  testId?: string;
}

/** 金额：千分位，保留后端给的小数位；不做任何计算。 */
export function Money({ value, withUnit = false, testId }: MoneyProps) {
  return (
    <span className="qm-number" data-testid={testId}>
      {formatMoney(value)}
      {withUnit ? " 元" : ""}
    </span>
  );
}
