import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makeAuditEvent } from "@/mocks/data";
import { AuditView } from "./AuditView";

afterEach(() => vi.unstubAllGlobals());

function search(value: string) {
  fireEvent.change(screen.getByLabelText("单号"), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: "查询" }));
}

describe("审计记录", () => {
  it("没有单号时显示字段错误，不查询", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    render(<AuditView />);

    search("   ");

    expect(screen.getByRole("alert")).toHaveTextContent("请输入单号");
    expect(screen.getByLabelText("单号")).toHaveAttribute("aria-invalid", "true");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("按编码后的单号查询，显示金额变化、操作人、原因和数据时间", async () => {
    const event = makeAuditEvent({
      actor_name: undefined,
      action: "REJECTED",
      reason: "数量过高",
      current_total_cny: "8000.00",
    });
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ items: [event] }));
    vi.stubGlobal("fetch", fetchMock);
    render(<AuditView />);

    search(" QM-20261207-0001 & ");

    expect(screen.getByTestId("loading-skeleton")).toBeInTheDocument();
    const table = await screen.findByRole("table", { name: "审计记录" });
    const row = within(table).getByRole("row", { name: /数量过高/ });
    expect(row).toHaveTextContent("驳回");
    expect(row).toHaveTextContent("B01");
    expect(row).toHaveTextContent("8,060.00/8,000.00/8,060.00");
    expect(row).toHaveTextContent("2026-12-07 06:00");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/audit?po_no=QM-20261207-0001%20%26",
      expect.objectContaining({ method: "GET" }),
    );
  });

  it.each([
    [403, "forbidden-state", "你没有权限"],
    [404, "empty-state", "没有找到这个单号的记录，或你没有权限查看"],
  ])("状态 %s 不泄露任何审计记录", async (status, testId, message) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status })));
    render(<AuditView />);
    search("QM-20261207-0001");

    expect(await screen.findByTestId(testId)).toHaveTextContent(message);
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("查询失败后可重试并显示空结果", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 500 }))
      .mockResolvedValueOnce(Response.json({ items: [] }));
    vi.stubGlobal("fetch", fetchMock);
    render(<AuditView />);
    search("QM-20261207-0001");

    fireEvent.click(await screen.findByRole("button", { name: "重新加载" }));

    expect(await screen.findByTestId("empty-state")).toHaveTextContent("没有找到这个单号的记录");
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[0][0]).toBe(fetchMock.mock.calls[1][0]);
  });
});
