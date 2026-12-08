import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SimulationView } from "./SimulationView";

const state = { check_date: "2026-12-07", data_synced_at: "2026-12-07T06:00:00+08:00" };

afterEach(() => vi.unstubAllGlobals());

function start() {
  const fetchMock = vi.fn().mockImplementation(async (path: string) => {
    switch (path) {
      case "/api/v1/simulation/state":
        return Response.json(state);
      case "/api/v1/simulation/sync":
        return Response.json({ voided_drafts: 2 });
      case "/api/v1/simulation/check-date":
      case "/api/v1/simulation/reset":
        return Response.json({});
      case "/api/v1/simulation/wms-po-lines":
        return Response.json({}, { status: 201 });
      default:
        throw new Error(`Unexpected request: ${path}`);
    }
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<SimulationView />);
  return fetchMock;
}

const change = (id: string, value: string) =>
  fireEvent.change(screen.getByTestId(id), { target: { value } });

describe("模拟入口", () => {
  it("按北京时间提交同步时间并报告实际作废数量", async () => {
    const fetchMock = start();
    expect(screen.getByTestId("loading-skeleton")).toBeInTheDocument();
    expect(await screen.findByTestId("simulation-state")).toHaveTextContent("2026-12-07 06:00");
    change("simulation-sync-input", "2026-12-08T06:30");
    fireEvent.click(screen.getByTestId("simulation-sync-button"));

    expect(await screen.findByTestId("simulation-sync-feedback")).toHaveTextContent(
      "作废了 2 张草稿",
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/simulation/sync",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ synced_at: "2026-12-08T06:30:00+08:00" }),
      }),
    );
    await waitFor(() =>
      expect(fetchMock).toHaveBeenLastCalledWith(
        "/api/v1/simulation/state",
        expect.objectContaining({ method: "GET" }),
      ),
    );
  });

  it("检查日与同步时间是独立的；日期成功提交", async () => {
    const fetchMock = start();
    await screen.findByTestId("simulation-state");
    change("simulation-check-date-input", "2026-12-08");
    fireEvent.click(screen.getByTestId("simulation-check-date-button"));

    expect(await screen.findByTestId("simulation-check-date-feedback")).toHaveTextContent(
      "检查日已设为 2026-12-08",
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/simulation/check-date",
      expect.objectContaining({
        method: "PUT",
        body: JSON.stringify({ check_date: "2026-12-08" }),
      }),
    );
    expect(fetchMock.mock.calls.map(([url]) => url)).not.toContain("/api/v1/simulation/sync");
  });

  it("无效的 WMS 数量不可提交；有效的导入数据会去掉空格并使用数值数量", async () => {
    const fetchMock = start();
    await screen.findByTestId("simulation-state");
    const submit = screen.getByTestId("simulation-wms-import-button");
    expect(submit).toBeDisabled();
    change("simulation-wms-source-ref-input", " QM-20261207-0001 ");
    change("simulation-wms-sku-input", " P0101 ");
    change("simulation-wms-qty-input", "0");
    expect(submit).toBeDisabled();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    change("simulation-wms-qty-input", "3");
    fireEvent.click(submit);

    expect(await screen.findByTestId("simulation-wms-feedback")).toHaveTextContent(
      "QM-20261207-0001 P0101 3 件",
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/simulation/wms-po-lines",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ source_ref: "QM-20261207-0001", sku: "P0101", qty: 3 }),
      }),
    );
  });

  it("恢复初始数据必须确认；打开再取消不会发出请求", async () => {
    const fetchMock = start();
    const reset = await screen.findByTestId("simulation-reset-button");
    fireEvent.click(reset);
    expect(screen.getByRole("dialog")).toHaveTextContent("所有采购单和审计记录会被清空");
    fireEvent.click(screen.getByTestId("simulation-reset-cancel-button"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    fireEvent.click(reset);
    fireEvent.click(screen.getByTestId("simulation-reset-confirm-button"));

    expect(await screen.findByTestId("simulation-reset-feedback")).toHaveTextContent(
      "采购单和审计记录已清空",
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/simulation/reset",
      expect.objectContaining({ method: "POST", body: "{}" }),
    );
  });

  it("写操作失败只显示后端原因，不触发刷新或成功提醒", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(Response.json(state))
      .mockResolvedValueOnce(
        Response.json({ error: { code: "BAD_REQUEST", message: "同步时间无效" } }, { status: 400 }),
      );
    vi.stubGlobal("fetch", fetchMock);
    render(<SimulationView />);

    fireEvent.click(await screen.findByTestId("simulation-sync-button"));
    expect(await screen.findByRole("alert")).toHaveTextContent("同步时间无效");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("没有权限时不呈现任何管理操作", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 403 })));
    render(<SimulationView />);

    expect(await screen.findByTestId("forbidden-state")).toBeInTheDocument();
    expect(screen.queryByTestId("simulation-reset-button")).not.toBeInTheDocument();
  });

  it("初始状态加载失败时可重新加载", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 500 }))
      .mockResolvedValueOnce(Response.json(state));
    vi.stubGlobal("fetch", fetchMock);
    render(<SimulationView />);

    fireEvent.click(await screen.findByRole("button", { name: "重新加载" }));
    expect(await screen.findByTestId("simulation-state")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
