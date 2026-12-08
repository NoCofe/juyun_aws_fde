import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makeOrder } from "@/mocks/data";
import { MyOrdersView } from "./MyOrdersView";

afterEach(() => vi.unstubAllGlobals());

describe("我的采购单", () => {
  it("列出状态、部分录入 WMS 提醒和被驳回采购单的重新生成入口", async () => {
    const submitted = makeOrder({ status: "SUBMITTED", lines_not_in_wms: 2 });
    const rejected = makeOrder({
      po_no: "QM-20261207-0002",
      status: "REJECTED",
      rejection_reason: "需核对库存",
    });
    const voided = makeOrder({
      po_no: "QM-20261207-0003",
      status: "VOID",
      void_reason: "REPLACED",
    });
    const draft = makeOrder({ po_no: "QM-20261207-0004" });
    const fetchMock = vi.fn().mockResolvedValue(
      Response.json({
        items: [submitted, rejected, voided, draft],
        reminders: [{ po_no: submitted.po_no, lines_not_in_wms: 2 }],
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<MyOrdersView />);

    const table = await screen.findByRole("table", { name: "我的采购单" });
    const submittedRow = within(table).getByRole("row", { name: new RegExp(submitted.po_no) });
    expect(within(submittedRow).getByRole("link", { name: submitted.po_no })).toHaveAttribute(
      "href",
      `/orders/${submitted.po_no}`,
    );
    expect(submittedRow).toHaveTextContent("还有 2 行没录入 WMS");
    const reminder = screen.getByTestId("my-orders-wms-reminder");
    expect(reminder).toHaveTextContent("请在 17:00 前录入");
    expect(reminder).toHaveTextContent(submitted.po_no);
    expect(reminder).not.toHaveTextContent(rejected.po_no);
    const rejectedRow = within(table).getByRole("row", { name: new RegExp(rejected.po_no) });
    expect(rejectedRow).toHaveTextContent("原因：需核对库存");
    expect(within(rejectedRow).getByRole("link", { name: "重新生成" })).toHaveAttribute(
      "href",
      "/replenishment/S01",
    );
    expect(within(table).getByRole("row", { name: new RegExp(voided.po_no) })).toHaveTextContent(
      "被新草稿替换",
    );
    expect(within(table).getByRole("row", { name: new RegExp(draft.po_no) })).not.toHaveTextContent(
      "没录入 WMS",
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/purchase-orders",
      expect.objectContaining({ method: "GET" }),
    );
  });

  it("列表加载失败可重试，空结果链接到今日补货", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(new Response(null, { status: 500 }))
        .mockResolvedValueOnce(Response.json({ items: [], reminders: [] })),
    );
    render(<MyOrdersView />);

    fireEvent.click(await screen.findByRole("button", { name: "重新加载" }));
    expect(await screen.findByTestId("empty-state")).toHaveTextContent("你还没有采购单");
    expect(screen.getByRole("link", { name: "去今日补货" })).toHaveAttribute(
      "href",
      "/replenishment",
    );
    expect(screen.queryByTestId("my-orders-wms-reminder")).not.toBeInTheDocument();
  });

  it("权限被拒时不显示任何采购单表格", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 403 })));
    render(<MyOrdersView />);

    expect(await screen.findByTestId("forbidden-state")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });
});
