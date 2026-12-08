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
