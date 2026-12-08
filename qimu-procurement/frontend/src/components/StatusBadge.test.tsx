import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MOA_NOT_MET_LABEL, ORDER_STATUS_LABELS } from "@/lib/labels";
import type { OrderStatus } from "@/lib/types";
import { StatusBadge } from "./StatusBadge";

describe("StatusBadge 状态标签同时有文字和图标", () => {
  it.each(Object.keys(ORDER_STATUS_LABELS) as OrderStatus[])("%s 显示中文和图标", (status) => {
    render(<StatusBadge status={status} />);
    const badge = screen.getByTestId("status-badge");
    expect(badge).toHaveTextContent(ORDER_STATUS_LABELS[status].text);
    const icon = badge.querySelector("svg");
    expect(icon).not.toBeNull();
    expect(icon).toHaveAttribute("aria-hidden", "true");
  });

  it("未达起订额显示差额文字和警告图标", () => {
    render(<StatusBadge label={MOA_NOT_MET_LABEL} suffix="差 3,570.00" />);
    const badge = screen.getByTestId("status-badge");
    expect(badge).toHaveTextContent("未达起订额 差 3,570.00");
    expect(screen.getByTestId("icon-warning")).toBeInTheDocument();
  });
});
