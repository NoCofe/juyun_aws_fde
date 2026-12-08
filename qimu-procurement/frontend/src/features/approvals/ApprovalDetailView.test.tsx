import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { makeOrder } from "@/mocks/data";
import { ApprovalDetailView } from "./ApprovalDetailView";

afterEach(() => vi.unstubAllGlobals());

it("批准后直接变为 IN_WMS 时，告知已批准并已全部录入", async () => {
  const order = makeOrder({ status: "PENDING_APPROVAL" });
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(Response.json(order))
      .mockResolvedValueOnce(
        Response.json({
          ...order,
          status: "IN_WMS",
          lines: order.lines.map((line) => ({ ...line, in_wms: true })),
          lines_not_in_wms: 0,
        }),
      ),
  );
  render(<ApprovalDetailView poNo={order.po_no} />);

  fireEvent.click(await screen.findByTestId("approval-approve-button"));

  expect(await screen.findByTestId("approval-result")).toHaveTextContent(
    "已批准，采购单已全部录入 WMS",
  );
  expect(screen.getByTestId("order-status")).toHaveTextContent("已入 WMS");
  expect(screen.queryByTestId("approval-approve-button")).toBeNull();
});

it("rejects only with a reason, allows correction after a server error, and displays the saved decision", async () => {
  const order = makeOrder({ status: "PENDING_APPROVAL" });
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json(order))
    .mockResolvedValueOnce(
      Response.json(
        { error: { code: "REASON_REQUIRED", message: "请补充具体原因" } },
        { status: 422 },
      ),
    )
    .mockResolvedValueOnce(
      Response.json({ ...order, status: "REJECTED", rejection_reason: "请复核数量" }),
    );
  vi.stubGlobal("fetch", fetch);
  render(<ApprovalDetailView poNo={order.po_no} />);

  fireEvent.click(await screen.findByRole("button", { name: "驳回" }));
  const reason = screen.getByRole("textbox", { name: "驳回原因（必填）" });
  const submit = screen.getByRole("button", { name: "确认驳回" });
  fireEvent.click(submit);
  expect(reason).toHaveAttribute("aria-invalid", "true");
  expect(fetch).toHaveBeenCalledOnce();

  fireEvent.change(reason, { target: { value: "复核" } });
  fireEvent.click(submit);
  expect(await screen.findByTestId("reject-dialog-error")).toHaveTextContent("请补充具体原因");
  expect(screen.getByRole("dialog")).toBeVisible();

  fireEvent.change(reason, { target: { value: " 请复核数量 " } });
  fireEvent.click(submit);
  expect(await screen.findByTestId("approval-result")).toHaveTextContent(
    "已驳回，原因：请复核数量",
  );
  expect(fetch).toHaveBeenLastCalledWith(
    `/api/v1/approvals/${order.po_no}/reject`,
    expect.objectContaining({ method: "POST", body: '{"reason":"请复核数量"}' }),
  );
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "批准" })).not.toBeInTheDocument();
});

it("keeps the approval controls available when approval fails, then shows the confirmed result", async () => {
  const order = makeOrder({ status: "PENDING_APPROVAL" });
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json(order))
    .mockResolvedValueOnce(Response.json({}, { status: 503 }))
    .mockResolvedValueOnce(Response.json({ ...order, status: "APPROVED" }));
  vi.stubGlobal("fetch", fetch);
  render(<ApprovalDetailView poNo={order.po_no} />);

  const button = await screen.findByRole("button", { name: "批准" });
  fireEvent.click(button);
  expect(await screen.findByTestId("approval-error")).toHaveTextContent("服务暂时出错");
  expect(button).toBeEnabled();
  fireEvent.click(button);
  expect(await screen.findByTestId("approval-result")).toHaveTextContent("已批准");
  expect(screen.queryByTestId("approval-error")).not.toBeInTheDocument();
  expect(fetch).toHaveBeenLastCalledWith(
    `/api/v1/approvals/${order.po_no}/approve`,
    expect.objectContaining({ method: "POST", body: "{}" }),
  );
});
