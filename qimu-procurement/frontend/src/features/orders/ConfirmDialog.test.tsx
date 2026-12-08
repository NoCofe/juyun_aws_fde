import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makeOrder } from "@/mocks/data";
import { ConfirmDialog } from "./ConfirmDialog";

afterEach(() => vi.unstubAllGlobals());

describe("ConfirmDialog 本人确认", () => {
  it.each([
    ["SUBMITTED", "60000.00", "已提交。请在 17:00 前把采购单录入 WMS"],
    ["PENDING_APPROVAL", "8060.00", "已转采购部经理审批"],
  ] as const)("只以后端返回的 %s 决定确认反馈", async (status, amount, expected) => {
    const draft = makeOrder({ version: 2, decision_amount_cny: amount });
    const confirmed = { ...draft, status };
    const fetchMock = vi.fn().mockResolvedValue(Response.json(confirmed));
    vi.stubGlobal("fetch", fetchMock);
    const onClose = vi.fn();
    const onConfirmed = vi.fn();
    render(<ConfirmDialog order={draft} open onClose={onClose} onConfirmed={onConfirmed} />);

    expect(fetchMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("confirm-dialog-submit-button"));
    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent(expected);
    expect(result).not.toHaveTextContent(
      status === "SUBMITTED" ? "已转采购部经理审批" : "请在 17:00 前",
    );
    expect(fetchMock).toHaveBeenCalledWith(
      `/api/v1/purchase-orders/${draft.po_no}/confirm`,
      expect.objectContaining({ method: "POST", body: '{"version":2}' }),
    );

    fireEvent.click(screen.getByTestId("confirm-dialog-done-button"));
    expect(onConfirmed).toHaveBeenCalledOnce();
    expect(onConfirmed).toHaveBeenCalledWith(confirmed);
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("已失效时不显示提交成功，而且允许重新生成", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json(
          {
            error: {
              code: "DRAFT_INVALID",
              message: "草稿已失效",
              details: { reason: "STALE_VERSION" },
            },
          },
          { status: 409 },
        ),
      ),
    );
    const onConfirmed = vi.fn();
    render(<ConfirmDialog order={makeOrder()} open onClose={vi.fn()} onConfirmed={onConfirmed} />);

    fireEvent.click(screen.getByTestId("confirm-dialog-submit-button"));

    expect(await screen.findByRole("alert")).toHaveTextContent("草稿已失效，请重新生成");
    expect(screen.getByTestId("confirm-dialog-submit-button")).toBeDisabled();
    expect(screen.getByTestId("confirm-dialog-regenerate-link")).toHaveAttribute(
      "href",
      "/replenishment/S01",
    );
    expect(onConfirmed).not.toHaveBeenCalled();
  });

  it("无法识别的返回状态不显示直接提交", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(Response.json(makeOrder({ status: "IN_WMS" }))),
    );
    render(<ConfirmDialog order={makeOrder()} open onClose={vi.fn()} onConfirmed={vi.fn()} />);

    fireEvent.click(screen.getByTestId("confirm-dialog-submit-button"));

    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("请查看采购单详情");
    expect(result).not.toHaveTextContent("请在 17:00 前");
  });
});
