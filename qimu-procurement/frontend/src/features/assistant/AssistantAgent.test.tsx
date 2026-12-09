// 二期：聊天窗口接 Agent 后的多轮会话、工具和依据显示、草稿提示和 Agent 不可用提示（FR2.1–FR2.3）。
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AssistantChatResponse } from "@/lib/types";
import { AssistantView } from "./AssistantView";

afterEach(() => vi.unstubAllGlobals());

function ask(question: string) {
  const textarea = screen.getByLabelText("你的问题");
  fireEvent.change(textarea, { target: { value: question } });
  fireEvent.keyDown(textarea, { key: "Enter" });
}

function bodyOf(fetchMock: ReturnType<typeof vi.fn>, call: number): unknown {
  const init = fetchMock.mock.calls[call][1] as RequestInit;
  return JSON.parse(String(init.body));
}

const planAnswer: AssistantChatResponse = {
  reply: "数据截至 2026-12-07 06:00。北岸布艺合计 8,060 元，已达起订额 8,000。",
  sources: [{ title: "补货规则说明", reference: "业务需求 §6 · R-07" }],
  links: [{ label: "查看补货方案", href: "/replenishment/S01" }],
  session_id: "sess-1",
  turn_id: 1,
  steps: [
    { type: "model", name: "us.amazon.nova-2-lite-v1:0", duration_ms: 1800 },
    { type: "tool", name: "replenishment_plan", duration_ms: 120 },
    { type: "tool", name: "unknown_tool", duration_ms: 4400 },
  ],
};

const draftAnswer: AssistantChatResponse = {
  reply: "已生成北岸布艺草稿 QM-20261207-0001，合计 8,060 元。",
  links: [{ label: "打开草稿", href: "/orders/QM-20261207-0001" }],
  session_id: "sess-1",
  turn_id: 2,
  steps: [{ type: "tool", name: "create_draft", duration_ms: 300 }],
};

describe("采购助手多轮会话", () => {
  it("后续提问带上同一个 session_id，新对话后不再带", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(Response.json(planAnswer))
      .mockResolvedValueOnce(Response.json(draftAnswer))
      .mockResolvedValueOnce(Response.json({ reply: "新会话", session_id: "sess-2" }));
    vi.stubGlobal("fetch", fetchMock);
    render(<AssistantView role="buyer" />);

    ask("北岸布艺怎么凑单？");
    await screen.findByText(/北岸布艺合计 8,060 元/);
    ask("那就生成草稿");
    await screen.findByText(/已生成北岸布艺草稿/);
    expect(bodyOf(fetchMock, 0)).toEqual({ message: "北岸布艺怎么凑单？" });
    expect(bodyOf(fetchMock, 1)).toEqual({ message: "那就生成草稿", session_id: "sess-1" });

    fireEvent.click(screen.getByTestId("assistant-new-conversation"));
    ask("今天该补哪些货？");
    await screen.findByText("新会话");
    expect(bodyOf(fetchMock, 2)).toEqual({ message: "今天该补哪些货？" });
  });

  it("不保存格式不对的会话编号", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(Response.json({ reply: "第一条", session_id: "bad id/../x" }))
      .mockResolvedValueOnce(Response.json({ reply: "第二条" }));
    vi.stubGlobal("fetch", fetchMock);
    render(<AssistantView role="buyer" />);
    ask("问题一");
    await screen.findByText("第一条");
    ask("问题二");
    await screen.findByText("第二条");
    expect(bodyOf(fetchMock, 1)).toEqual({ message: "问题二" });
  });
});

describe("回答的依据显示", () => {
  it("显示本轮用到的工具和耗时、数据时点，不显示模型调用", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(planAnswer)));
    render(<AssistantView role="buyer" />);
    ask("北岸布艺怎么凑单？");

    const steps = await screen.findByTestId("assistant-steps");
    expect(within(steps).getByText("供应商补货方案")).toBeInTheDocument();
    expect(within(steps).getByText("replenishment_plan · 120 毫秒")).toBeInTheDocument();
    expect(within(steps).getByText("unknown_tool")).toBeInTheDocument();
    expect(within(steps).getByText("unknown_tool · 4.4 秒")).toBeInTheDocument();
    expect(within(steps).queryByText(/nova/)).not.toBeInTheDocument();
    expect(screen.getByTestId("assistant-data-time")).toHaveTextContent(
      "数据截至 2026-12-07 06:00",
    );
    expect(screen.getByText("补货规则说明")).toBeInTheDocument();
    expect(screen.queryByTestId("assistant-draft-notice")).not.toBeInTheDocument();
  });

  it("数据可能过期时醒目提示", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json({
          reply: "数据截至 2026-12-06 06:00，数据可能过期。北岸布艺合计 8,060 元。",
        }),
      ),
    );
    render(<AssistantView role="buyer" />);
    ask("今天该补哪些货？");
    const time = await screen.findByTestId("assistant-data-time");
    expect(time).toHaveTextContent("数据截至 2026-12-06 06:00；数据可能过期，请留意同步时间");
    expect(time).toHaveClass("qm-assistant-data-stale");
  });

  it("草稿回答显示采购单链接和本人确认提示", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(draftAnswer)));
    render(<AssistantView role="buyer" />);
    ask("生成北岸布艺的草稿");
    expect(await screen.findByTestId("assistant-draft-notice")).toHaveTextContent(
      "草稿已生成，助手不会替你提交。请打开采购单页面核对后本人确认。",
    );
    expect(screen.getByRole("link", { name: /打开草稿/ })).toHaveAttribute(
      "href",
      "/orders/QM-20261207-0001",
    );
    expect(screen.getByText("生成采购单草稿")).toBeInTheDocument();
  });
});

describe("Agent 不可用", () => {
  it.each([
    ["buyer", ["今日补货", "我的采购单"]],
    ["manager", ["待审批"]],
  ] as const)("%s 看到错误说明和一期页面入口", async (role, pages) => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          Response.json(
            { error: { code: "AGENT_UNAVAILABLE", message: "助手暂时无法回答，请稍后再试" } },
            { status: 503 },
          ),
        ),
    );
    render(<AssistantView role={role} />);
    ask("今天该补哪些货？");
    const alert = await screen.findByTestId("assistant-error");
    expect(alert).toHaveTextContent("助手暂时无法回答，请稍后再试");
    const fallback = within(alert).getByTestId("assistant-error-fallback");
    expect(
      within(fallback)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(pages);
  });
});
