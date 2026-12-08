import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { mockOverview } from "@/mocks/data";
import { OverviewView } from "./OverviewView";

afterEach(() => vi.unstubAllGlobals());

it("一个供应商没有起订额时，仍显示该行及其他供应商的补货卡片", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      Response.json({
        ...mockOverview,
        moas_applied: [
          ...(mockOverview.moas_applied ?? []),
          { supplier_id: "S99", supplier_name: "无起订额供应商", moa: null, next_moa: null },
        ],
      }),
    ),
  );
  render(<OverviewView />);

  const table = await screen.findByTestId("moas-applied-table");
  expect(within(table).getByRole("row", { name: /无起订额供应商/ })).toHaveTextContent("未配置");
  expect(screen.getByTestId("supplier-card-S01")).toBeInTheDocument();
});

it("按后端结果统计，并用卡片筛选供应商", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(mockOverview)));
  render(<OverviewView />);

  const all = await screen.findByRole("button", { name: /待处理供应商/ });
  const shortfall = screen.getByRole("button", { name: /未达起订额/ });
  expect(all).toHaveTextContent("5 家");
  expect(shortfall).toHaveTextContent("1 家");
  expect(all).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(shortfall);
  expect(shortfall).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByTestId("supplier-card-S04")).toBeInTheDocument();
  expect(screen.queryByTestId("supplier-card-S01")).not.toBeInTheDocument();

  fireEvent.click(all);
  expect(screen.getByTestId("supplier-card-S01")).toBeInTheDocument();
});
