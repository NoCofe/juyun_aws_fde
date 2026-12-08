// 显示格式。金额是后端给的精确小数字符串，这里只做字符串处理，不转成浮点数。

const MONEY_PATTERN = /^(-)?(\d+)(?:\.(\d+))?$/;

/** "8060.00" 显示为 "8,060.00"；不合法的输入原样返回。 */
export function formatMoney(value: string | null | undefined): string {
  if (value === null || value === undefined) return "-";
  const trimmed = value.trim();
  const match = MONEY_PATTERN.exec(trimmed);
  if (!match) return trimmed;
  const [, sign = "", integer, fraction] = match;
  const grouped = integer.replace(/^0+(?=\d)/, "").replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return fraction === undefined ? `${sign}${grouped}` : `${sign}${grouped}.${fraction}`;
}

const DATE_TIME_PATTERN = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/;

/** "2026-12-07T06:00:00+08:00" 显示为 "2026-12-07 06:00"（按后端给的时区原样显示）。 */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "-";
  const match = DATE_TIME_PATTERN.exec(value);
  return match ? `${match[1]} ${match[2]}` : value;
}

/** 日期原样显示 YYYY-MM-DD */
export function formatDate(value: string | null | undefined): string {
  if (!value) return "-";
  return value.slice(0, 10);
}
