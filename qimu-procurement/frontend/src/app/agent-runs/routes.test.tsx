// 运行记录三个页面：登录后按路由参数请求对应接口；顶栏对经理和管理员显示「运行记录」。
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { API_PREFIX } from "@/lib/api";
import { menusFor } from "@/lib/labels";
import { SessionProvider } from "@/lib/session";
import type { Role } from "@/lib/types";
import { mockUsers } from "@/mocks/data";
import AgentRunByPoPage from "./by-po/[poNo]/page";
import AgentRunsPage from "./page";
import AgentRunDetailPage from "./[sessionId]/page";

const nav = vi.hoisted(() => ({
  router: { replace: vi.fn(), push: vi.fn() },
  params: { sessionId: "sess%2F1", poNo: "QM-20261207-0001" },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => nav.router,
  usePathname: () => "/agent-runs",
  useParams: () => nav.params,
}));

function mockApi(role: Role) {
  const user = Object.values(mockUsers).find((candidate) => candidate.role === role);
  const fetcher = vi.fn(async (path: string) =>
    path === API_PREFIX + "/auth/me"
      ? Response.json(user)
      : Response.json({ error: { code: "FORBIDDEN", message: "没有权限" } }, { status: 403 }),
  );
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

beforeEach(() => vi.stubEnv("NEXT_PUBLIC_QM_USE_MOCKS", "0"));
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("运行记录路由", () => {
  it.each([
    [AgentRunsPage, "admin", "/agent-runs?page=1"],
    [AgentRunDetailPage, "manager", "/agent-runs/sess%2F1"],
    [AgentRunByPoPage, "buyer", "/agent-runs/by-po/QM-20261207-0001"],
  ] as const)("请求对应接口（%#，%s）", async (Page, role, path) => {
    const fetcher = mockApi(role);
    render(
      <SessionProvider>
        <Page />
      </SessionProvider>,
    );
    await waitFor(() =>
      expect(fetcher).toHaveBeenCalledWith(
        API_PREFIX + path,
        expect.objectContaining({ method: "GET" }),
      ),
    );
    expect(await screen.findByTestId("forbidden-state")).toBeVisible();
  });

  it("顶栏只对经理和管理员显示运行记录", () => {
    const keys = (role: Role) => menusFor(role).map((item) => item.key);
    expect(keys("manager")).toEqual(["approvals", "audit", "assistant", "agent-runs"]);
    expect(keys("admin")).toEqual(["simulation", "audit", "agent-runs"]);
    expect(keys("buyer")).not.toContain("agent-runs");
    expect(
      menusFor("manager", ["approvals", "agent-runs"]).filter((m) => m.key === "agent-runs"),
    ).toHaveLength(1);
  });
});
