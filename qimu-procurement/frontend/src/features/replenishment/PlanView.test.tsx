import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { mockPlans } from "@/mocks/data";
import { PlanView } from "./PlanView";

const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

afterEach(() => vi.unstubAllGlobals());

describe("PlanView 联调", () => {
  it("没有当前起订额时解释原因，不生成草稿", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(Response.json({ ...mockPlans.S01, moa: null, lines: [] })),
    );
    render(<PlanView supplierId="S01" />);

    expect(await screen.findByTestId("plan-missing-moa")).toHaveTextContent(
      "未配置当前生效的起订额",
    );
    expect(screen.getByTestId("moa-text")).toHaveTextContent("2026-12-08 起为 9,000.00");
    expect(screen.queryByTestId("plan-generate-draft-button")).toBeNull();
  });

  it("让后端判断凑单资格，原样显示停产拒绝原因", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(Response.json(mockPlans.S04))
      .mockResolvedValueOnce(
        Response.json(
          { error: { code: "DISCONTINUED_PRODUCT", message: "水晶吊灯已停产，不能用来凑单" } },
          { status: 422 },
        ),
      );
    vi.stubGlobal("fetch", fetchMock);
    render(<PlanView supplierId="S04" />);

    fireEvent.change(await screen.findByLabelText("商品编号"), { target: { value: " P0405 " } });
    fireEvent.click(screen.getByTestId("plan-top-up-button"));

    expect(await screen.findByTestId("plan-top-up-feedback")).toHaveTextContent(
      "水晶吊灯已停产，不能用来凑单",
    );
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/v1/replenishment/suppliers/S04/top-up-check",
      expect.objectContaining({ method: "POST", body: '{"sku":"P0405"}' }),
    );
    expect(screen.queryByTestId("plan-generate-draft-button")).toBeNull();
  });
});

it("only navigates to the newly saved draft after the API succeeds", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json(mockPlans.S01))
    .mockResolvedValueOnce(Response.json({}, { status: 503 }))
    .mockResolvedValueOnce(Response.json({ po_no: "PO/42" }, { status: 201 }));
  vi.stubGlobal("fetch", fetch);
  render(<PlanView supplierId="S01" />);

  const button = await screen.findByRole("button", { name: "生成采购单草稿" });
  fireEvent.click(button);
  expect(await screen.findByTestId("plan-generate-error")).toHaveTextContent("服务暂时出错");
  expect(push).not.toHaveBeenCalled();
  expect(button).toBeEnabled();

  fireEvent.click(button);
  await vi.waitFor(() => expect(push).toHaveBeenCalledWith("/orders/PO%2F42"));
  expect(fetch).toHaveBeenLastCalledWith(
    "/api/v1/purchase-orders/drafts",
    expect.objectContaining({ method: "POST", body: '{"supplier_id":"S01"}' }),
  );
  expect(fetch).toHaveBeenCalledTimes(3);
});
