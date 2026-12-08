import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiRequest, toApiError } from "./api";
import { approveOrder, logout, resetSimulation } from "./endpoints";
import type { ErrorBody } from "./types";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const belowMoaBody: ErrorBody = {
  error: {
    code: "BELOW_MOA",
    message: "改完后低于起订额",
    details: { max_reducible_cny: "60.00" },
  },
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("统一错误格式解析成 ApiError", () => {
  it("读出 code、message、details 和状态码", async () => {
    const error = await toApiError(jsonResponse(422, belowMoaBody));
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(422);
    expect(error.code).toBe("BELOW_MOA");
    expect(error.message).toBe("改完后低于起订额");
    expect(error.details).toEqual({ max_reducible_cny: "60.00" });
  });

  it("响应体不是统一格式时按状态码给中文说明", async () => {
    const error = await toApiError(new Response("Internal Server Error", { status: 500 }));
    expect(error.code).toBe("SERVER_ERROR");
    expect(error.message).toBe("服务暂时出错，请稍后重试");
  });

  it("apiRequest 带 Cookie、写请求带 JSON 请求头，失败时抛出 ApiError", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(409, {
        error: {
          code: "DRAFT_INVALID",
          message: "草稿已失效",
          details: { reason: "STALE_VERSION" },
        },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      apiRequest("/purchase-orders/QM-20261207-0001/confirm", {
        method: "POST",
        body: { version: 1 },
      }),
    ).rejects.toMatchObject({
      status: 409,
      code: "DRAFT_INVALID",
      details: { reason: "STALE_VERSION" },
    });

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/purchase-orders/QM-20261207-0001/confirm");
    expect(init.credentials).toBe("include");
    expect((init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
    expect(init.body).toBe(JSON.stringify({ version: 1 }));
  });

  it("退出、批准和恢复初始数据也发送 application/json", async () => {
    const fetchMock = vi.fn().mockImplementation(() => new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    await logout();
    await approveOrder("QM-20261207-0001");
    await resetSimulation();

    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/v1/auth/logout",
      "/api/v1/approvals/QM-20261207-0001/approve",
      "/api/v1/simulation/reset",
    ]);
    for (const [, init] of fetchMock.mock.calls as [string, RequestInit][]) {
      expect(init.headers).toMatchObject({ "Content-Type": "application/json" });
      expect(init.body).toBe("{}");
    }
  });

  it("网络不通时抛出 NETWORK_ERROR", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    await expect(apiRequest("/auth/me", { redirectOn401: false })).rejects.toMatchObject({
      status: 0,
      code: "NETWORK_ERROR",
    });
  });
});
