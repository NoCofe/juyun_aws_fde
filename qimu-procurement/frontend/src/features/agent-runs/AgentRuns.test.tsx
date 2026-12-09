// 助手运行记录：会话列表、单个会话轨迹、按单号找生成对话、无权限状态（FR7.3、FR7.4）。
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OrderDetailView } from "@/features/orders/OrderDetailView";
import { makeOrder, mockUsers } from "@/mocks/data";
import { AgentRunByPoView, AgentRunDetailView } from "./AgentRunDetailView";
import { AgentRunsView } from "./AgentRunsView";
import { makeRunDetail, makeRunList, makeSession } from "./fixtures";
import { formatDuration, formatTokens } from "./runLabels";

afterEach(() => vi.unstubAllGlobals());

const forbidden = () =>
  Response.json(
    { error: { code: "FORBIDDEN", message: "没有权限", details: {} } },
    { status: 403 },
  );

describe("会话列表", () => {
  it("显示用户、开始时间、轮数、token 和状态，并能打开轨迹", async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json(makeRunList()));
    vi.stubGlobal("fetch", fetchMock);
    render(<AgentRunsView />);

    const table = await screen.findByTestId("agent-runs-table");
    const [row] = within(table).getAllByTestId("agent-runs-table-row");
    expect(row).toHaveTextContent("B01（采购员）");
    expect(row).toHaveTextContent("AgentCore");
    expect(row).toHaveTextContent("2026-12-08 10:00");
    expect(row).toHaveTextContent("6400 / 800");
    expect(row).toHaveTextContent("正常");
    expect(within(row).getByTestId("agent-runs-open-link")).toHaveAttribute(
      "href",
      "/agent-runs/sess-1",
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/agent-runs?page=1",
      expect.objectContaining({ method: "GET" }),
    );
    expect(screen.getByTestId("agent-runs-prev-button")).toBeDisabled();
    expect(screen.getByTestId("agent-runs-next-button")).toBeDisabled();
  });

  it("按页请求下一页", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(Response.json(makeRunList({ total: 120 })))
      .mockResolvedValueOnce(
        Response.json(
          makeRunList({ page: 2, total: 120, items: [makeSession({ session_id: "sess-51" })] }),
        ),
      )
      .mockResolvedValueOnce(Response.json(makeRunList({ total: 120 })));
    vi.stubGlobal("fetch", fetchMock);
    render(<AgentRunsView />);

    expect(await screen.findByTestId("agent-runs-page")).toHaveTextContent(
      "第 1 / 3 页，共 120 个会话",
    );
    fireEvent.click(screen.getByTestId("agent-runs-next-button"));
    expect(await screen.findByTestId("agent-runs-page")).toHaveTextContent("第 2 / 3 页");
    expect(fetchMock).toHaveBeenLastCalledWith("/api/v1/agent-runs?page=2", expect.anything());
    fireEvent.click(screen.getByTestId("agent-runs-prev-button"));
    expect(await screen.findByTestId("agent-runs-page")).toHaveTextContent("第 1 / 3 页");
  });

  it("没有记录、没有权限、加载失败时分别提示", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(Response.json(makeRunList({ items: [], total: 0 }))),
    );
    const empty = render(<AgentRunsView />);
    expect(await screen.findByTestId("agent-runs-empty")).toHaveTextContent("还没有助手对话记录");
    empty.unmount();

    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(forbidden()));
    const denied = render(<AgentRunsView />);
    expect(await screen.findByTestId("forbidden-state")).toHaveTextContent(
      "你没有权限查看助手运行记录",
    );
    expect(screen.queryByTestId("agent-runs-table")).not.toBeInTheDocument();
    denied.unmount();

    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          Response.json({ error: { code: "X", message: "坏了" } }, { status: 500 }),
        ),
    );
    render(<AgentRunsView />);
    expect(await screen.findByTestId("error-state")).toHaveTextContent("坏了");
  });
});

describe("会话轨迹", () => {
  it("按轮次和步骤顺序显示问题、回答、模型和工具调用的摘要、耗时、token 和错误", async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json(makeRunDetail()));
    vi.stubGlobal("fetch", fetchMock);
    render(<AgentRunDetailView sessionId="sess-1" role="admin" />);

    const turns = await screen.findAllByTestId("agent-run-turn");
    expect(screen.getByText("会话 sess-1")).toBeVisible();
    expect(within(screen.getByTestId("agent-run-session")).getByText("正常")).toBeVisible();
    expect(turns.map((turn) => within(turn).getByRole("heading").textContent)).toEqual([
      "第 1 轮 · 出错 · 2026-12-08 10:00",
      "第 2 轮 · 正常 · 2026-12-08 10:01",
    ]);
    expect(turns[0]).toHaveTextContent("北岸布艺怎么凑单？");
    expect(turns[0]).toHaveTextContent("工具超时");
    expect(turns[0]).toHaveTextContent("本轮没有记录模型调用或工具调用");
    const rows = within(turns[1]).getAllByTestId("agent-run-steps-row");
    expect(rows[0]).toHaveTextContent("模型调用");
    expect(rows[0]).toHaveTextContent("1.5 秒");
    expect(rows[0]).toHaveTextContent("1600 / 40");
    expect(rows[1]).toHaveTextContent("生成采购单草稿（create_draft）");
    expect(rows[1]).toHaveTextContent('{"supplier_id": "S01"}');
    expect(rows[1]).toHaveTextContent("QM-20261207-0001 合计 8060.00");
    expect(turns[1]).toHaveTextContent("是（用户明确要求）");
    expect(turns[1]).toHaveTextContent("1-trace-2");
    expect(within(turns[1]).queryByTestId("agent-run-order-link")).not.toBeInTheDocument();
    expect(screen.getByTestId("agent-run-session")).toHaveTextContent(
      "v3 · us.amazon.nova-2-lite-v1:0",
    );
    expect(screen.getByTestId("agent-run-back-link")).toHaveAttribute("href", "/agent-runs");
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/agent-runs/sess-1", expect.anything());
  });

  it("会话尚无对话时仍能从顶层会话字段显示详情和空状态", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json({
          ...makeSession({ session_id: "empty-session", turn_count: 0, last_status: null }),
          turns: [],
        }),
      ),
    );
    render(<AgentRunDetailView sessionId="empty-session" role="buyer" />);

    const session = await screen.findByTestId("agent-run-session");
    expect(screen.getByText("会话 empty-session")).toBeVisible();
    expect(within(session).getByText("-")).toBeVisible();
    expect(screen.queryByTestId("agent-run-turn")).toBeNull();
  });

  it("采购员从采购单找到生成对话，并能回到草稿", async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json(makeRunDetail()));
    vi.stubGlobal("fetch", fetchMock);
    render(<AgentRunByPoView poNo="QM-20261207-0001" role="buyer" />);

    expect(await screen.findByTestId("agent-run-order-link")).toHaveAttribute(
      "href",
      "/orders/QM-20261207-0001",
    );
    expect(screen.getByTestId("agent-run-back-link")).toHaveAttribute("href", "/orders");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/agent-runs/by-po/QM-20261207-0001",
      expect.anything(),
    );
  });

  it("不是对话生成的单、无权限、加载失败", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          Response.json({ error: { code: "NOT_FOUND", message: "无" } }, { status: 404 }),
        ),
    );
    const missing = render(<AgentRunByPoView poNo="QM-20261207-0009" role="buyer" />);
    expect(await screen.findByTestId("empty-state")).toHaveTextContent(
      "采购单 QM-20261207-0009 不是由助手对话生成的",
    );
    missing.unmount();

    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(forbidden()));
    const denied = render(<AgentRunDetailView sessionId="sess-9" role="manager" />);
    expect(await screen.findByTestId("forbidden-state")).toHaveTextContent(
      "你没有权限查看这个会话",
    );
    denied.unmount();

    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("oops", { status: 500 })));
    render(<AgentRunDetailView sessionId="sess-9" role="manager" />);
    expect(await screen.findByTestId("error-state")).toBeInTheDocument();
  });

  it("采购单详情页提供「查看生成对话」入口", async () => {
    const order = makeOrder();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(order)));
    render(<OrderDetailView poNo={order.po_no} user={mockUsers.B01} />);
    expect(await screen.findByTestId("order-agent-run-link")).toHaveAttribute(
      "href",
      `/agent-runs/by-po/${order.po_no}`,
    );
  });
});

describe("显示格式", () => {
  it("耗时和 token", () => {
    expect(formatDuration(120)).toBe("120 毫秒");
    expect(formatDuration(4400)).toBe("4.4 秒");
    expect(formatDuration(null)).toBe("-");
    expect(formatDuration(-1)).toBe("-");
    expect(formatTokens(null, null)).toBe("-");
    expect(formatTokens(10, null)).toBe("10 / -");
  });
});
