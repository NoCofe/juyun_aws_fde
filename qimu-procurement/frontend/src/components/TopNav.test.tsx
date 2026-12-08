import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { mockUsers } from "@/mocks/data";
import { TopNav } from "./TopNav";

vi.mock("next/navigation", () => ({ usePathname: () => "/replenishment/S01" }));

describe("TopNav", () => {
  it("shows the brand and keeps buyer navigation scoped, including active detail routes", () => {
    const onLogout = vi.fn();
    render(<TopNav user={mockUsers.B01} onLogout={onLogout} />);

    expect(screen.getByRole("link", { name: /栖木采购/ })).toHaveAttribute("href", "/");
    const nav = screen.getByRole("navigation", { name: "主菜单" });
    expect(within(nav).getByRole("link", { name: "今日补货" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(nav).getByRole("link", { name: "我的采购单" })).toHaveAttribute(
      "href",
      "/orders",
    );
    expect(within(nav).queryByRole("link", { name: "待审批" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "退出" }));
    expect(onLogout).toHaveBeenCalledOnce();
  });

  it("does not expose workspace navigation in the login header", () => {
    render(<TopNav user={null} />);
    expect(screen.getByRole("link", { name: /栖木采购/ })).toBeInTheDocument();
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "退出" })).not.toBeInTheDocument();
  });
});
