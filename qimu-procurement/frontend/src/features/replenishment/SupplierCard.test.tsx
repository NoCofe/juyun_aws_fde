import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeSupplierSummary } from "@/mocks/data";
import { SupplierCard } from "./SupplierCard";

describe("SupplierCard 补货卡片", () => {
  it("已达起订额：显示合计、起订额、状态和查看凑单方案按钮", () => {
    render(<SupplierCard supplier={makeSupplierSummary()} />);

    expect(screen.getByRole("heading", { level: 2, name: "北岸布艺" })).toBeInTheDocument();
    expect(screen.getByTestId("supplier-card-total")).toHaveTextContent("8,060.00");
    expect(screen.getByTestId("moa-text")).toHaveTextContent("起订额 8,000.00（2026-01-01 起");
    expect(screen.getByTestId("moa-text")).toHaveTextContent("2026-12-08 起为 9,000.00");
    expect(screen.getByTestId("supplier-card-status")).toHaveTextContent("已达起订额");
    expect(screen.queryByTestId("supplier-card-approval-tag")).toBeNull();
    const action = screen.getByTestId("supplier-card-action-button");
    expect(action).toHaveTextContent("查看凑单方案");
    expect(action).toHaveAttribute("href", "/replenishment/S01");
  });

  it("未达起订额：显示差额和查看处理选项", () => {
    const supplier = makeSupplierSummary({
      supplier_id: "S04",
      supplier_name: "明光灯饰",
      meets_moa: false,
      gap_cny: "3570.00",
      next_action: "VIEW_OPTIONS",
    });
    render(<SupplierCard supplier={supplier} />);

    expect(screen.getByTestId("supplier-card-status")).toHaveTextContent("未达起订额 差 3,570.00");
    expect(screen.getByTestId("supplier-card-action-button")).toHaveTextContent("查看处理选项");
  });

  it("需经理审批时显示黄色标签；已有草稿时按钮进入草稿", () => {
    const supplier = makeSupplierSummary({
      supplier_id: "S03",
      supplier_name: "山川家具",
      needs_approval: true,
      next_action: "VIEW_DRAFT",
      draft: { po_no: "QM-20261207-0002", version: 2 },
    });
    render(<SupplierCard supplier={supplier} />);

    expect(screen.getByTestId("supplier-card-approval-tag")).toHaveTextContent("需经理审批");
    expect(screen.getByTestId("supplier-card-draft")).toHaveTextContent("QM-20261207-0002，版本 2");
    expect(screen.getByTestId("supplier-card-action-button")).toHaveAttribute(
      "href",
      "/orders/QM-20261207-0002",
    );
  });
});
