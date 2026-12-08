import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { mockPlans } from "@/mocks/data";
import { PlanView } from "./PlanView";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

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
