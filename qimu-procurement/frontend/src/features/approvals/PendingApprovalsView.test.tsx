import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makeOrder } from "@/mocks/data";
import { PendingApprovalsView } from "./PendingApprovalsView";

afterEach(() => vi.unstubAllGlobals());

describe("经理待审批列表", () => {
  it("从后端读取审批摘要，用判定金额和单号链接到审批详情", async () => {
    const order = makeOrder({
      status: "PENDING_APPROVAL",
      supplier_name: "山川家具",
      current_total_cny: "49440.00",
      decision_amount_cny: "50420.00",
      confirmed_at: "2026-12-07T10:00:00+08:00",
    });
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ items: [order] }));
    vi.stubGlobal("fetch", fetchMock);
    render(<PendingApprovalsView />);

    const table = await screen.findByRole("table", { name: "待审批采购单" });
    const row = within(table).getByRole("row", { name: /山川家具/ });
    expect(row).toHaveTextContent("林悦");
    expect(row).toHaveTextContent("50,420.00");
    expect(row).not.toHaveTextContent("49,440.00");
    expect(row).toHaveTextContent("2026-12-07 10:00");
    expect(screen.getByText("1 张待审批")).toBeInTheDocument();
    expect(within(row).getByRole("link", { name: "审批" })).toHaveAttribute(
      "href",
      `/approvals/${order.po_no}`,
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/approvals/pending",
      expect.objectContaining({ method: "GET" }),
    );
  });

  it("加载失败可重试，列表为空时提示无需处理", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(new Response(null, { status: 500 }))
        .mockResolvedValueOnce(Response.json({ items: [] })),
    );
    render(<PendingApprovalsView />);

    fireEvent.click(await screen.findByRole("button", { name: "重新加载" }));
    expect(await screen.findByTestId("empty-state")).toHaveTextContent("现在没有等你审批的采购单");
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("权限被拒时不显示待审批详情链接", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 403 })));
    render(<PendingApprovalsView />);

    expect(await screen.findByTestId("forbidden-state")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "审批" })).not.toBeInTheDocument();
  });
});
