import { describe, expect, it } from "vitest";
import { formatDateTime, formatMoney } from "./format";

describe("formatMoney 金额字符串显示千分位", () => {
  it("给整数部分加千分位，保留后端给的小数", () => {
    expect(formatMoney("8060.00")).toBe("8,060.00");
    expect(formatMoney("50420.00")).toBe("50,420.00");
    expect(formatMoney("1234567.89")).toBe("1,234,567.89");
  });

  it("三位以内不加逗号，负数保留符号", () => {
    expect(formatMoney("60.00")).toBe("60.00");
    expect(formatMoney("-3570.00")).toBe("-3,570.00");
  });

  it("空值显示短横线，不合法的字符串原样返回", () => {
    expect(formatMoney(null)).toBe("-");
    expect(formatMoney("abc")).toBe("abc");
  });
});

describe("formatDateTime", () => {
  it("按后端给的时区显示到分钟", () => {
    expect(formatDateTime("2026-12-07T06:00:00+08:00")).toBe("2026-12-07 06:00");
  });
});
