import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makeOrder } from "@/mocks/data";
import { DraftEditor } from "./DraftEditor";

afterEach(() => vi.unstubAllGlobals());

const originalOrder = makeOrder();
const order = makeOrder({
  version: 2,
  moa: { ...originalOrder.moa, moa_cny: "7000.00" },
  max_reducible_cny: "1060.00",
});

function EditableOrder() {
  const [draft, setDraft] = useState(order);
  return <DraftEditor order={draft} onChange={setDraft} />;
}

const changeQuantity = (qty: number) =>
  fireEvent.change(screen.getByTestId("draft-line-P0101-qty-input"), {
    target: { value: String(qty) },
  });

describe("采购单草稿编辑", () => {
  it("只保存减量和被删除的凑单行，并以返回版本金额为准", async () => {
    const saved = makeOrder({
      ...order,
      version: 3,
      current_total_cny: "7680.00",
      max_reducible_cny: "680.00",
      lines: order.lines
        .filter((line) => line.sku !== "P0102")
        .map((line) => (line.sku === "P0101" ? { ...line, qty: 44, amount_cny: "5280.00" } : line)),
    });
    const fetchMock = vi.fn().mockResolvedValue(Response.json(saved));
    vi.stubGlobal("fetch", fetchMock);
    render(<EditableOrder />);
    const save = screen.getByTestId("draft-save-button");
    const confirm = screen.getByTestId("draft-confirm-button");
    expect(save).toBeDisabled();
    expect(screen.queryByTestId("draft-line-P0101-remove-button")).not.toBeInTheDocument();
    const remove = screen.getByTestId("draft-line-P0102-remove-button");
    const removableQty = screen.getByTestId("draft-line-P0102-qty-input");
    fireEvent.click(remove);
    expect(remove).toHaveTextContent("撤销删除");
    expect(removableQty).toBeDisabled();
    fireEvent.click(remove);
    expect(removableQty).toBeEnabled();
    expect(save).toBeDisabled();
    expect(confirm).toBeEnabled();

    changeQuantity(44);
    fireEvent.click(remove);
    expect(confirm).toBeDisabled();
    expect(screen.getByText("有未保存的修改，请先保存再确认")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
    fireEvent.click(save);

    expect(await screen.findByTestId("draft-message")).toHaveTextContent("已保存，当前版本 3");
    expect(screen.getByTestId("order-current-total")).toHaveTextContent("7,680.00");
    expect(screen.getByTestId("draft-max-reducible")).toHaveTextContent("680.00");
    expect(screen.queryByTestId("draft-line-P0102-qty-input")).not.toBeInTheDocument();
    expect(save).toBeDisabled();
    expect(confirm).toBeEnabled();
    expect(fetchMock).toHaveBeenCalledOnce();
    expect(fetchMock).toHaveBeenCalledWith(
      `/api/v1/purchase-orders/${order.po_no}/lines`,
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ version: 2, lines: [{ sku: "P0101", qty: 44 }], remove: ["P0102"] }),
      }),
    );
  });

  it("低于起订额时保留编辑内容，不显示保存成功或允许确认", async () => {
    const onChange = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json(
          {
            error: {
              code: "BELOW_MOA",
              message: "低于起订额",
              details: { max_reducible_cny: "60.00" },
            },
          },
          { status: 422 },
        ),
      ),
    );
    render(<DraftEditor order={originalOrder} onChange={onChange} />);
    changeQuantity(44);
    fireEvent.click(screen.getByTestId("draft-save-button"));

    expect(await screen.findByTestId("draft-message")).toHaveTextContent("最多只能减少 60.00 元");
    expect(screen.getByTestId("draft-line-P0101-qty-input")).toHaveValue(44);
    expect(screen.getByTestId("draft-confirm-button")).toBeDisabled();
    expect(onChange).not.toHaveBeenCalled();
  });

  it("草稿过期时禁止继续修改或提交，提供重新生成入口", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json(
          {
            error: {
              code: "DRAFT_INVALID",
              message: "草稿已失效",
              details: { reason: "DATA_RESYNCED" },
            },
          },
          { status: 409 },
        ),
      ),
    );
    render(<EditableOrder />);
    changeQuantity(44);
    fireEvent.click(screen.getByTestId("draft-save-button"));

    expect(await screen.findByTestId("draft-message")).toHaveTextContent("数据已重新同步");
    expect(screen.getByTestId("draft-regenerate-link")).toHaveAttribute(
      "href",
      "/replenishment/S01",
    );
    expect(screen.getByTestId("draft-line-P0101-qty-input")).toBeDisabled();
    expect(screen.getByTestId("draft-save-button")).toBeDisabled();
    expect(screen.getByTestId("draft-confirm-button")).toBeDisabled();
  });

  it("打开本人确认对话框但未确认时，不发送提交请求", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    render(<EditableOrder />);

    fireEvent.click(screen.getByTestId("draft-confirm-button"));
    expect(screen.getByRole("dialog")).toHaveTextContent("本人确认提交");
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("confirm-dialog-cancel-button"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
