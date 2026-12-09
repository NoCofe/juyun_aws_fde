import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { menusFor } from "@/lib/labels";
import { AssistantView } from "./AssistantView";
import { safeAssistantHref, safeSourceHref } from "./safeHref";

afterEach(() => vi.unstubAllGlobals());

function enterMessage(question: string) {
  const textarea = screen.getByLabelText("你的问题");
  fireEvent.change(textarea, { target: { value: question } });
  fireEvent.keyDown(textarea, { key: "Enter" });
}

describe("采购助手对话", () => {
  it("推荐问题只填入输入栏，不自动发送；经理只看到经理入口", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    render(<AssistantView role="manager" />);

    expect(screen.queryByRole("button", { name: /今日补货/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /待审批采购单/ }));
    const textarea = screen.getByLabelText("你的问题");
    expect(textarea).toHaveValue("今天有哪些单等我批？");
    expect(textarea).toHaveFocus();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("发送 JSON、显示原文和制度依据，只呈现允许的应用内链接", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      Response.json({
        reply: "<b>超过 50,000 元</b>须审批",
        sources: [{ title: "采购审批权限表（2026 版）", reference: "第 6.1 节" }],
        links: [
          { label: "查看采购单", href: "/orders/QM-20261207-0001" },
          { label: "外部页面", href: "https://example.test/orders" },
          { label: "其他角色入口", href: "/approvals" },
        ],
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<AssistantView role="buyer" />);

    enterMessage("  多少钱要经理批？  ");

    expect(await screen.findByText("<b>超过 50,000 元</b>须审批")).toBeInTheDocument();
    expect(screen.queryByText("超过 50,000 元", { exact: true })).not.toBeInTheDocument();
    expect(screen.getByText("采购审批权限表（2026 版）")).toBeInTheDocument();
    expect(screen.getByText("第 6.1 节")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "查看采购单" })).toHaveAttribute(
      "href",
      "/orders/QM-20261207-0001",
    );
    expect(screen.queryByRole("link", { name: "外部页面" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "其他角色入口" })).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledExactlyOnceWith(
      "/api/v1/assistant/chat",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ message: "多少钱要经理批？" }),
      }),
    );
  });

  it("只将最近的语境凭据传回服务端，新对话清除消息和凭据", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(Response.json({ reply: "第一条回复", context: "opaque-context" }))
      .mockResolvedValueOnce(Response.json({ reply: "第二条回复", context: "updated-context" }))
      .mockResolvedValueOnce(Response.json({ reply: "新回复" }));
    vi.stubGlobal("fetch", fetchMock);
    render(<AssistantView role="buyer" />);

    enterMessage("先看北岸布艺");
    await screen.findByText("第一条回复");
    enterMessage("详细说说");
    await screen.findByText("第二条回复");
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/v1/assistant/chat",
      expect.objectContaining({
        body: JSON.stringify({ message: "详细说说", context: "opaque-context" }),
      }),
    );
    expect(screen.queryByText("opaque-context")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("assistant-new-conversation"));
    expect(screen.queryByText("第一条回复")).not.toBeInTheDocument();
    enterMessage("这是一个新问题");
    await screen.findByText("新回复");
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      "/api/v1/assistant/chat",
      expect.objectContaining({ body: JSON.stringify({ message: "这是一个新问题" }) }),
    );
  });

  it("等待时不重复发送，网络异常后保留可继续使用的输入框", async () => {
    let resolve!: (response: Response) => void;
    const fetchMock = vi.fn().mockImplementation(
      () =>
        new Promise<Response>((done) => {
          resolve = done;
        }),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<AssistantView role="buyer" />);

    enterMessage("今天该补哪些货？");
    expect(screen.getByRole("status")).toHaveTextContent("正在处理问题");
    expect(screen.getByTestId("assistant-send-button")).toBeDisabled();
    enterMessage("还想看审批规则");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    resolve(
      Response.json(
        { error: { code: "SERVICE_ERROR", message: "服务暂时不可用" } },
        { status: 503 },
      ),
    );

    expect(await screen.findByTestId("assistant-error")).toHaveTextContent("服务暂时不可用");
    await waitFor(() => expect(screen.getByTestId("assistant-send-button")).toBeEnabled());
    expect(screen.getByLabelText("你的问题")).toHaveValue("还想看审批规则");
  });
});

describe("预发版本提示", () => {
  afterEach(() => vi.unstubAllEnvs());
  it("连 STAGING 端点时在对话顶部显示未通过发布门禁的提示", () => {
    vi.stubEnv("NEXT_PUBLIC_QM_AGENT_CHANNEL", "STAGING");
    render(<AssistantView role="buyer" />);
    expect(screen.getByTestId("assistant-staging-notice")).toHaveTextContent(
      "预发版本，未通过发布门禁：回答仅供试用，以采购单页面为准。",
    );
  });
  it.each(["PROD", "rules", undefined])("渠道为 %s 时不显示预发提示", (channel) => {
    vi.stubEnv("NEXT_PUBLIC_QM_AGENT_CHANNEL", channel);
    render(<AssistantView role="manager" />);
    expect(screen.queryByTestId("assistant-staging-notice")).not.toBeInTheDocument();
  });
});

describe("采购助手权限和链接白名单", () => {
  it("只给采购员、经理显示对话入口，不改变现有菜单顺序", () => {
    expect(menusFor("buyer", ["replenishment", "my-orders"]).map((item) => item.key)).toEqual([
      "replenishment",
      "my-orders",
      "assistant",
    ]);
    expect(
      menusFor("manager", ["approvals", "audit", "assistant"]).filter(
        (item) => item.key === "assistant",
      ),
    ).toHaveLength(1);
    expect(
      menusFor("admin", ["simulation", "audit", "assistant", "constructor"]).map(
        (item) => item.key,
      ),
    ).toEqual(["simulation", "audit", "agent-runs"]);
  });

  it.each([
    "//example.test/orders",
    "/orders/../approvals",
    "/orders/%2e%2e",
    "/orders?next=/audit",
    "/orders/1/confirm",
    "/orders#fragment",
    "/audit",
    " /orders",
  ])("拒绝超出允许范围的地址：%s", (href) => expect(safeAssistantHref(href, "buyer")).toBeNull());
});

describe("采购知识的公开原文", () => {
  it.each([
    ["buyer", /起订门槛/, "MOQ 和 MOA 有什么区别？"],
    ["manager", /三单匹配/, "什么是三单匹配？"],
  ] as const)("给 %s 推荐适合的采购知识问题", (role, name, prompt) => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    render(<AssistantView role={role} />);

    fireEvent.click(screen.getByRole("button", { name }));
    expect(screen.getByLabelText("你的问题")).toHaveValue(prompt);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("展示可信的原文入口，内部制度与不可信来源保持纯文字", async () => {
    const external = "https://learn.microsoft.com/en-us/dynamics365/supply-chain/";
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json({
          reply: "通用采购知识，不是公司制度。",
          sources: [
            {
              title: "Microsoft Learn",
              reference: "Dynamics 365 Supply Chain Management",
              url: external,
            },
            { title: "采购审批权限表（2026 版）", reference: "公司制度第 6.1 节", url: null },
            {
              title: "未验证出处",
              reference: "原文地址不可用",
              url: "https://learn.microsoft.com.example.test/",
            },
          ],
        }),
      ),
    );
    render(<AssistantView role="manager" />);
    enterMessage("什么是三单匹配？");

    const source = await screen.findByRole("link", { name: /查看原文：Microsoft Learn/ });
    expect(source).toHaveAttribute("href", external);
    expect(source).toHaveAttribute("target", "_blank");
    expect(source).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText("采购审批权限表（2026 版）")).toBeInTheDocument();
    expect(screen.getByText("未验证出处")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /查看原文/ })).toHaveLength(1);
  });

  it.each([
    "https://learn.microsoft.com/en-us/",
    "https://docs.oracle.com/",
    "https://help.sap.com/docs/",
    "https://gs1.org/standards/",
    "https://support.gs1.org/support/",
  ])("允许精确且安全的出版社地址：%s", (url) => {
    expect(safeSourceHref(url)).toBe(url);
  });

  it("归一化主机名和默认 HTTPS 端口", () => {
    expect(safeSourceHref("HTTPS://LEARN.MICROSOFT.COM:443/en-us/")).toBe(
      "https://learn.microsoft.com/en-us/",
    );
  });

  it.each([
    "http://learn.microsoft.com/",
    "//learn.microsoft.com/",
    "https://learn.microsoft.com.example.test/",
    "https://not-learn.microsoft.com/",
    "https://learn.microsoft.com./",
    "https://learn.microsoft.com:8443/",
    "https://other.test@learn.microsoft.com/",
    "https://@learn.microsoft.com/",
    "https://learn.microsoft.com@other.test/",
    "https://%6cearn.microsoft.com/",
    "https://learn.microsoft.com\\other.test/",
    " https://learn.microsoft.com/",
  ])("拒绝不符合白名单的公开地址：%s", (url) => {
    expect(safeSourceHref(url)).toBeNull();
  });
});
