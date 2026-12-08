import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { API_PREFIX, UNAUTHENTICATED_EVENT } from "@/lib/api";
import { SessionProvider } from "@/lib/session";
import type { Role } from "@/lib/types";
import { mockUsers } from "@/mocks/data";
import ApprovalsPage from "./approvals/page";
import ApprovalDetailPage from "./approvals/[poNo]/page";
import AuditPage from "./audit/page";
import LoginPage from "./login/page";
import OrderDetailPage from "./orders/[poNo]/page";
import MyOrdersPage from "./orders/page";
import HomePage from "./page";
import ReplenishmentPage from "./replenishment/page";
import SupplierPlanPage from "./replenishment/[supplierId]/page";
import SimulationPage from "./simulation/page";

const nav = vi.hoisted(() => ({
  router: { replace: vi.fn(), push: vi.fn() },
  params: { poNo: "PO%2F9", supplierId: "S01" },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => nav.router,
  usePathname: () => "/",
  useParams: () => nav.params,
}));

const users = Object.values(mockUsers);

function response(data: unknown, status = 200) {
  return Response.json(data, { status });
}

function mockApi(role?: Role, routeStatus = 403) {
  const user = users.find((candidate) => candidate.role === role);
  const fetcher = vi.fn(async (path: string) => {
    if (path === API_PREFIX + "/auth/me") {
      return user ? response(user) : response({}, 401);
    }
    if (path === API_PREFIX + "/auth/logout") return new Response(null, { status: 204 });
    return response({}, routeStatus);
  });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_QM_USE_MOCKS", "0");
  nav.router.replace.mockClear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("route access with the real session provider", () => {
  it.each([
    ["buyer", "/replenishment"],
    ["manager", "/approvals"],
    ["admin", "/simulation"],
    [undefined, "/login"],
  ] as const)("redirects %s from the home page to %s", async (role, target) => {
    mockApi(role);
    render(
      <SessionProvider>
        <HomePage />
      </SessionProvider>,
    );
    await waitFor(() => expect(nav.router.replace).toHaveBeenCalledWith(target));
  });

  it.each([
    [ReplenishmentPage, "buyer", "/replenishment/overview"],
    [SupplierPlanPage, "buyer", "/replenishment/suppliers/S01/plan"],
    [MyOrdersPage, "buyer", "/purchase-orders"],
    [OrderDetailPage, "buyer", "/purchase-orders/PO%2F9"],
    [ApprovalsPage, "manager", "/approvals/pending"],
    [ApprovalDetailPage, "manager", "/purchase-orders/PO%2F9"],
    [SimulationPage, "admin", "/simulation/state"],
  ] as const)("loads the API for the route when signed in as %s (%s)", async (Page, role, path) => {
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
  });

  it.each([
    [ApprovalsPage, "buyer"],
    [AuditPage, "buyer"],
    [SimulationPage, "manager"],
    [OrderDetailPage, "admin"],
    [SupplierPlanPage, "manager"],
  ] as const)(
    "does not request protected data when the role is wrong (%s, %s)",
    async (Page, role) => {
      const fetcher = mockApi(role);
      render(
        <SessionProvider>
          <Page />
        </SessionProvider>,
      );
      expect(await screen.findByText("你没有权限查看这个页面")).toBeVisible();
      expect(fetcher).toHaveBeenCalledTimes(1);
      expect(fetcher).toHaveBeenCalledWith(API_PREFIX + "/auth/me", expect.anything());
    },
  );

  it("redacts protected content and redirects an anonymous visitor", async () => {
    const fetcher = mockApi();
    render(
      <SessionProvider>
        <MyOrdersPage />
      </SessionProvider>,
    );
    await waitFor(() => expect(nav.router.replace).toHaveBeenCalledWith("/login"));
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("retries a session error without revealing protected content first", async () => {
    const fetcher = mockApi("admin");
    fetcher.mockResolvedValueOnce(response({}, 503));
    render(
      <SessionProvider>
        <AuditPage />
      </SessionProvider>,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("服务暂时出错");
    expect(fetcher).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "重新加载" }));
    expect(await screen.findByRole("heading", { name: "审计记录" })).toBeVisible();
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it("clears the visible session on expiry", async () => {
    mockApi("admin");
    render(
      <SessionProvider>
        <AuditPage />
      </SessionProvider>,
    );
    expect(await screen.findByRole("heading", { name: "审计记录" })).toBeVisible();
    act(() => {
      window.dispatchEvent(new Event(UNAUTHENTICATED_EVENT));
    });
    expect(nav.router.replace).toHaveBeenCalledWith("/login");
    expect(screen.queryByRole("heading", { name: "审计记录" })).not.toBeInTheDocument();
  });

  it("uses the logout endpoint before redirecting", async () => {
    const fetcher = mockApi("admin");
    render(
      <SessionProvider>
        <AuditPage />
      </SessionProvider>,
    );
    fireEvent.click(await screen.findByRole("button", { name: "退出" }));
    await waitFor(() => expect(nav.router.replace).toHaveBeenCalledWith("/login"));
    expect(fetcher).toHaveBeenCalledWith(
      API_PREFIX + "/auth/logout",
      expect.objectContaining({ method: "POST", credentials: "include" }),
    );
  });

  it("signs in from the branded login route and takes the manager to approvals", async () => {
    const fetcher = mockApi();
    const manager = users.find((candidate) => candidate.role === "manager");
    fetcher.mockImplementation(async (path) =>
      path.endsWith("/login") ? response({ user: manager, token: "unused" }) : response({}, 401),
    );
    render(
      <SessionProvider>
        <LoginPage />
      </SessionProvider>,
    );
    expect(screen.getByRole("heading", { name: "登录栖木采购" })).toBeVisible();
    await waitFor(() => expect(fetcher).toHaveBeenCalledOnce());
    fireEvent.change(screen.getByLabelText(/账号/), { target: { value: manager?.user_id } });
    fireEvent.change(screen.getByLabelText(/密码/), { target: { value: "test-password" } });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));
    await waitFor(() => expect(nav.router.replace).toHaveBeenCalledWith("/approvals"));
  });
});
