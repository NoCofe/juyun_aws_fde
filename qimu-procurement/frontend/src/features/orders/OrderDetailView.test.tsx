import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makeOrder, mockUsers } from "@/mocks/data";
import { OrderDetailView } from "./OrderDetailView";

const defaultOrder = makeOrder();
const poNo = defaultOrder.po_no;

afterEach(() => vi.unstubAllGlobals());

describe("采购单详情", () => {
  it("只有采购员查看草稿时出现编辑和本人确认入口", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(Response.json(defaultOrder))
      .mockResolvedValueOnce(Response.json(defaultOrder));
    vi.stubGlobal("fetch", fetchMock);
    const buyer = render(<OrderDetailView poNo={poNo} user={mockUsers.B01} />);

    expect(await screen.findByTestId("draft-lines-table")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "本人确认提交" })).toBeEnabled();
    expect(screen.getByTestId("order-back-link")).toHaveAttribute("href", "/orders");
    buyer.unmount();

    render(<OrderDetailView poNo={poNo} user={mockUsers.M01} />);
    expect(await screen.findByTestId("order-lines-table")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "本人确认提交" })).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      `/api/v1/purchase-orders/${poNo}`,
      expect.objectContaining({ method: "GET" }),
    );
  });

  it("被驳回采购单显示原因和重新生成链接，但不允许直接确认", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json(
          makeOrder({
            status: "REJECTED",
            rejection_reason: "需核对预算",
          }),
        ),
      ),
    );
    render(<OrderDetailView poNo={poNo} user={mockUsers.B01} />);

    expect(await screen.findByTestId("order-rejection-reason")).toHaveTextContent("需核对预算");
    expect(screen.getByRole("link", { name: "重新生成" })).toHaveAttribute(
      "href",
      "/replenishment/S01",
    );
    expect(screen.queryByRole("button", { name: "本人确认提交" })).not.toBeInTheDocument();
    expect(screen.queryByTestId("order-lines-not-in-wms")).not.toBeInTheDocument();
  });

  it("作废草稿会说明原因并保持只读", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          Response.json(makeOrder({ status: "VOID", void_reason: "DATA_UPDATED" })),
        ),
    );
    render(<OrderDetailView poNo={poNo} user={mockUsers.B01} />);

    expect(await screen.findByTestId("order-void-bar")).toHaveTextContent("已作废：数据已更新");
    expect(screen.getByTestId("order-lines-table")).toBeInTheDocument();
    expect(screen.queryByTestId("draft-save-button")).not.toBeInTheDocument();
  });

  it("批准后显示部分录入 WMS 的汇总和逐行状态", async () => {
    const lines = defaultOrder.lines.map((line, index) => ({ ...line, in_wms: index === 0 }));
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          Response.json(makeOrder({ status: "APPROVED", lines_not_in_wms: 2, lines })),
        ),
    );
    render(<OrderDetailView poNo={poNo} user={mockUsers.B01} />);

    expect(await screen.findByTestId("order-lines-not-in-wms")).toHaveTextContent(
      "还有 2 行没录入 WMS",
    );
    const table = screen.getByTestId("order-lines-table");
    expect(
      within(table).getByRole("row", { name: new RegExp(lines[0].product_name) }),
    ).toHaveTextContent("已录入");
    expect(
      within(table).getByRole("row", { name: new RegExp(lines[1].product_name) }),
    ).toHaveTextContent("未录入");
  });

  it.each([
    [403, "forbidden-state", "你没有权限查看这张采购单"],
    [404, "empty-state", "没有找到这张采购单"],
  ])("状态 %s 不显示采购单数据", async (status, id, message) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status })));
    render(<OrderDetailView poNo={poNo} user={mockUsers.B01} />);

    expect(await screen.findByTestId(id)).toHaveTextContent(message);
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("详情加载失败后可以重试", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(new Response(null, { status: 500 }))
        .mockResolvedValueOnce(Response.json(makeOrder({ status: "SUBMITTED" }))),
    );
    render(<OrderDetailView poNo={poNo} user={mockUsers.B01} />);

    fireEvent.click(await screen.findByRole("button", { name: "重新加载" }));
    expect(await screen.findByTestId("order-status")).toHaveTextContent("已提交");
  });
});
